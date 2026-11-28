from collections import Counter
from datetime import datetime, timedelta, timezone
import os
import secrets
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session
import httpx

from .database import ActivityLog, MenuItem, Order, OrderItem, SessionLocal, User, get_db, init_db, password_hash, verify_password
from .schemas import CancellationRequest, CommandRequest, DemoOrderRequest, LoginRequest, MenuAvailabilityUpdate, MenuItemCreate, MenuItemUpdate, OrderCreate, ParsedCommand, PriorityUpdate, SignupRequest, StatusUpdate
from .services import STATIONS, enrich_item, extract_order_ids, find_item, find_mentioned_items, is_delayed, log, order_status, parse_command, serialize_order

app = FastAPI(title="Loud-Kitchen API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)
clients: set[WebSocket] = set()
init_db()
sessions: dict[str, dict] = {}
login_attempts: dict[str, list[datetime]] = {}


@app.on_event("startup")
def startup() -> None:
    init_db()


async def broadcast(event: dict) -> None:
    stale = []
    for client in clients:
        try:
            await client.send_json(event)
        except Exception:
            stale.append(client)
    for client in stale:
        clients.discard(client)


def current_user(db: Session, authorization: str = Header(default="")) -> dict:
    token = authorization.removeprefix("Bearer ").strip()
    session = sessions.get(token)
    if session and datetime.now(timezone.utc) - session["created"] <= timedelta(minutes=480):
        return session
    if session:
        sessions.pop(token, None)
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY")
    if not token or not supabase_url or not supabase_key:
        raise HTTPException(401, "Authentication required")
    try:
        response = httpx.get(
            f"{supabase_url.rstrip('/')}/auth/v1/user",
            headers={"Authorization": f"Bearer {token}", "apikey": supabase_key},
            timeout=5,
        )
    except httpx.HTTPError as error:
        raise HTTPException(503, "Authentication provider unavailable") from error
    if response.status_code != 200:
        raise HTTPException(401, "Invalid or expired authentication token")
    payload = response.json()
    metadata = payload.get("user_metadata") or {}
    app_metadata = payload.get("app_metadata") or {}
    return {
        "id": payload.get("id"),
        "name": metadata.get("name") or payload.get("email", "").split("@")[0],
        "email": payload.get("email", ""),
        "role": app_metadata.get("role", "STATION_COOK"),
    }


def require_role(user: dict, roles: set[str]) -> None:
    if user["role"] not in roles:
        raise HTTPException(403, "This role cannot perform that action")


@app.get("/api/health")
def health() -> dict:
    try:
        with SessionLocal() as db:
            db.scalar(select(func.count(MenuItem.id)))
        return {"status": "ok", "database": "ok", "mode": "demo", "provider": "rule-based"}
    except Exception:
        raise HTTPException(503, "Database unavailable")


@app.get("/health")
def root_health() -> dict:
    return health()


@app.post("/api/auth/signup")
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> dict:
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(422, "Enter a valid email address")
    if len(payload.password) < 8 or not any(c.isdigit() for c in payload.password):
        raise HTTPException(422, "Password must contain at least 8 characters and one number")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account already exists for this email")
    user = User(email=email, name=payload.name.strip(), role="STATION_COOK", password_hash=password_hash(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    token = secrets.token_urlsafe(32)
    sessions[token] = {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "created": datetime.now(timezone.utc)}
    return {"token": token, "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role}}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    email = payload.email.strip().lower()
    now = datetime.now(timezone.utc)
    attempts = [t for t in login_attempts.get(email, []) if now - t < timedelta(minutes=15)]
    login_attempts[email] = attempts
    if len(attempts) >= 5:
        raise HTTPException(429, "Too many login attempts. Wait 15 minutes.")
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        attempts.append(now)
        raise HTTPException(401, "Invalid email or password")
    token = secrets.token_urlsafe(32)
    sessions[token] = {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "created": now}
    login_attempts[email] = []
    return {"token": token, "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role}}


@app.get("/api/auth/session")
def session(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> dict:
    user = current_user(db, authorization)
    return {"user": {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"]}}


@app.post("/api/auth/logout")
def logout(authorization: str = Header(default="")) -> dict:
    sessions.pop(authorization.removeprefix("Bearer ").strip(), None)
    return {"status": "logged_out"}


@app.get("/api/menu")
def menu(db: Session = Depends(get_db)) -> list[dict]:
    return [{"id": i.id, "name": i.name, "category": i.category, "price": i.price, "station": i.station, "available": i.available, "prep_minutes": i.prep_minutes} for i in db.scalars(select(MenuItem).order_by(MenuItem.category, MenuItem.name)).all()]


@app.post("/api/menu")
async def create_menu_item(payload: MenuItemCreate, db: Session = Depends(get_db)) -> dict:
    if db.scalar(select(MenuItem).where(MenuItem.name.ilike(payload.name.strip()))):
        raise HTTPException(409, "A menu item with that name already exists")
    item = MenuItem(
        name=payload.name.strip(),
        category=payload.category.strip().upper(),
        price=payload.price,
        station=payload.station.strip(),
        prep_minutes=payload.prep_minutes,
        aliases=payload.aliases.strip(),
        available=True,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    await broadcast({"event": "MENU_UPDATED", "item_id": item.id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return {"id": item.id, "name": item.name, "category": item.category, "price": item.price, "station": item.station, "available": item.available, "prep_minutes": item.prep_minutes}


@app.patch("/api/menu/{item_id}")
async def edit_menu_item(item_id: int, payload: MenuItemUpdate, db: Session = Depends(get_db)) -> dict:
    item = db.get(MenuItem, item_id)
    if not item:
        raise HTTPException(404, "Menu item not found")
    changes = payload.model_dump(exclude_none=True)
    if "name" in changes:
        duplicate = db.scalar(select(MenuItem).where(MenuItem.name.ilike(changes["name"].strip()), MenuItem.id != item_id))
        if duplicate:
            raise HTTPException(409, "A menu item with that name already exists")
        changes["name"] = changes["name"].strip()
    if "category" in changes:
        changes["category"] = changes["category"].strip().upper()
    if "station" in changes:
        changes["station"] = changes["station"].strip()
    if "aliases" in changes:
        changes["aliases"] = changes["aliases"].strip()
    for field, value in changes.items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    await broadcast({"event": "MENU_UPDATED", "item_id": item.id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return {"id": item.id, "name": item.name, "category": item.category, "price": item.price, "station": item.station, "available": item.available, "prep_minutes": item.prep_minutes}


@app.get("/api/orders")
def orders(status: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    result = [serialize_order(o) for o in db.scalars(select(Order).order_by(Order.created_at.desc())).all()]
    return [o for o in result if status is None or o["status"] == status]


@app.post("/api/orders")
async def create_order(payload: OrderCreate, db: Session = Depends(get_db)) -> dict:
    order = Order(customer_ref=payload.customer_ref, priority=payload.priority)
    for requested in payload.items:
        item = find_item(db, requested.get("name"))
        quantity = requested.get("quantity", 1)
        if not item:
            raise HTTPException(404, f"Menu item not found: {requested.get('name')}")
        if not isinstance(quantity, int) or quantity < 1:
            raise HTTPException(422, "Quantity must be a positive integer")
        order.items.append(OrderItem(menu_item=item, quantity=quantity))
    db.add(order)
    db.commit()
    db.refresh(order)
    await broadcast({"event": "ORDER_CREATED", "order_id": order.id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return serialize_order(order)


@app.patch("/api/orders/{order_id}/priority")
async def update_priority(order_id: int, payload: PriorityUpdate, db: Session = Depends(get_db)) -> dict:
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    order.priority = payload.priority
    db.add(ActivityLog(command_id=f"priority-{order_id}-{secrets.token_hex(4)}", action="SET_PRIORITY", transcript=f"Priority set to {payload.priority}", order_id=order_id, result=f"Order {order_id} priority set to {payload.priority}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_UPDATED", "order_id": order_id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return serialize_order(order)


@app.patch("/api/orders/{order_id}/items/{item_id}")
async def update_item(order_id: int, item_id: int, payload: StatusUpdate, db: Session = Depends(get_db)) -> dict:
    item = db.scalar(select(OrderItem).where(OrderItem.id == item_id, OrderItem.order_id == order_id))
    if not item:
        raise HTTPException(404, "Order item not found")
    if item.status == "CANCELLED":
        raise HTTPException(409, "Cannot modify cancelled item")
    allowed = {"PENDING": {"PREPARING", "READY"}, "PREPARING": {"READY"}, "READY": {"COMPLETED"}, "COMPLETED": set()}
    if payload.status not in allowed.get(item.status, set()):
        raise HTTPException(409, f"Cannot move {item.status.lower()} item to {payload.status.lower()}")
    item.status = payload.status
    db.add(ActivityLog(command_id=f"status-{item.id}-{secrets.token_hex(4)}", action="UPDATE_ITEM_STATUS", transcript=f"Moved {item.menu_item.name} to {payload.status}", order_id=order_id, item_name=item.menu_item.name, result=f"{item.menu_item.name} moved to {payload.status.lower()}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_ITEM_UPDATED", "order_id": order_id, "station": item.menu_item.station, "timestamp": datetime.now(timezone.utc).isoformat()})
    return serialize_order(item.order)


@app.post("/api/orders/{order_id}/cancel")
async def cancel_order(order_id: int, payload: CancellationRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    cancellable = [item for item in order.items if item.status in {"PENDING", "PREPARING", "READY"}]
    if not cancellable:
        raise HTTPException(409, "Order has no cancellable items")
    for item in cancellable:
        item.status = "CANCELLED"
    reason = payload.reason.strip() or "Staff cancellation"
    db.add(ActivityLog(command_id=f"cancel-order-{order_id}-{secrets.token_hex(4)}", action="CANCEL_ORDER", transcript=reason, order_id=order_id, item_name=None, result=f"Cancelled order: {reason}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_CANCELLED", "order_id": order_id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return serialize_order(order)


@app.post("/api/orders/{order_id}/items/{item_id}/cancel")
async def cancel_item(order_id: int, item_id: int, payload: CancellationRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER", "STATION_COOK"})
    item = db.scalar(select(OrderItem).where(OrderItem.id == item_id, OrderItem.order_id == order_id))
    if not item:
        raise HTTPException(404, "Order item not found")
    if item.status == "READY":
        raise HTTPException(409, "A ready item cannot be cancelled")
    if item.status == "CANCELLED":
        raise HTTPException(409, "Item is already cancelled")
    item.status = "CANCELLED"
    reason = payload.reason.strip() or "Staff cancellation"
    db.add(ActivityLog(command_id=f"cancel-item-{item.id}-{secrets.token_hex(4)}", action="CANCEL_ITEM", transcript=reason, order_id=order_id, item_name=item.menu_item.name, result=f"Cancelled {item.menu_item.name}: {reason}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_ITEM_CANCELLED", "order_id": order_id, "item_id": item_id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return serialize_order(item.order)


@app.patch("/api/menu/{item_id}/availability")
async def update_menu_availability(item_id: int, payload: MenuAvailabilityUpdate, db: Session = Depends(get_db)) -> dict:
    item = db.get(MenuItem, item_id)
    if not item:
        raise HTTPException(404, "Menu item not found")
    item.available = payload.available
    db.add(ActivityLog(command_id=f"menu-{item.id}-{secrets.token_hex(4)}", action="UPDATE_MENU_AVAILABILITY", transcript=f"{item.name} availability changed", item_name=item.name, result=f"{item.name} marked {'available' if item.available else 'unavailable'}", voice_based=False))
    db.commit()
    await broadcast({"event": "MENU_UPDATED", "item_id": item_id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return {"id": item.id, "name": item.name, "available": item.available}


@app.post("/api/demo/order")
async def create_demo_order(payload: DemoOrderRequest, db: Session = Depends(get_db)) -> dict:
    menu = db.scalars(select(MenuItem).where(MenuItem.available == True)).all()
    if len(menu) < 2:
        raise HTTPException(409, "No available menu items")
    next_id = (db.query(Order).order_by(Order.id.desc()).first().id + 1) if db.query(Order).first() else 111
    selected = menu[(next_id * 7) % len(menu)], menu[(next_id * 11) % len(menu)]
    order = Order(id=next_id, customer_ref=f"{payload.source} · New arrival", priority="URGENT" if payload.source != "DINE-IN" else "NORMAL")
    order.items = [OrderItem(menu_item=selected[0], quantity=1), OrderItem(menu_item=selected[1], quantity=1)]
    db.add(order)
    db.commit()
    db.refresh(order)
    await broadcast({"event": "DEMO_ORDER_CREATED", "order_id": order.id, "source": payload.source, "timestamp": datetime.now(timezone.utc).isoformat()})
    return serialize_order(order)


@app.post("/api/demo/reset")
def reset_demo(db: Session = Depends(get_db)) -> dict:
    db.query(ActivityLog).delete()
    db.query(OrderItem).delete()
    db.query(Order).delete()
    db.commit()
    init_db()
    return {"status": "reset", "message": "Demo data restored"}


@app.get("/api/stations")
def stations(db: Session = Depends(get_db)) -> list[dict]:
    items = db.scalars(select(OrderItem).join(OrderItem.menu_item)).all()
    return [{"name": station, "active_items": sum(i.status not in {"READY", "CANCELLED"} and i.menu_item.station == station for i in items), "delayed_items": sum(is_delayed(i) and i.menu_item.station == station for i in items), "items": [{"order_id": i.order_id, "name": i.menu_item.name, "quantity": i.quantity, "status": i.status, "priority": i.order.priority} for i in items if i.menu_item.station == station and i.status not in {"READY", "CANCELLED"}]} for station in STATIONS]


@app.get("/api/activity")
def activity(db: Session = Depends(get_db)) -> list[dict]:
    return [{"id": a.id, "command_id": a.command_id, "action": a.action, "transcript": a.transcript, "order_id": a.order_id, "item_name": a.item_name, "result": a.result, "voice_based": a.voice_based, "created_at": a.created_at.isoformat()} for a in db.scalars(select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(50)).all()]


@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db)) -> dict:
    order_list = db.scalars(select(Order)).all()
    items = [item for order in order_list for item in order.items]
    completed = sum(order_status(o) == "COMPLETED" for o in order_list)
    delayed = sum(is_delayed(i) for i in items)
    avg = sum((i.menu_item.prep_minutes for i in items if i.status == "READY"), 0) / max(1, sum(i.status == "READY" for i in items))
    return {"total_orders": len(order_list), "completed_orders": completed, "pending_orders": sum(order_status(o) == "PENDING" for o in order_list), "preparing_orders": sum(order_status(o) == "PREPARING" for o in order_list), "delayed_items": delayed, "average_prep_minutes": round(avg, 1), "status_breakdown": dict(Counter(order_status(o) for o in order_list)), "station_workload": {station: sum(i.menu_item.station == station and i.status not in {"READY", "CANCELLED"} for i in items) for station in STATIONS}, "priority_breakdown": dict(Counter(o.priority for o in order_list))}


@app.post("/api/voice/parse", response_model=ParsedCommand)
def voice_parse(payload: CommandRequest, db: Session = Depends(get_db)) -> ParsedCommand:
    parsed = enrich_item(db, parse_command(payload.transcript, payload.language, payload.command_id), payload.transcript)
    return parsed


@app.post("/api/voice/transcribe")
async def transcribe_audio(
    audio: UploadFile = File(...),
    language: str = Form("en-IN"),
):
    provider = os.getenv("TRANSCRIPTION_PROVIDER", "demo").lower()
    api_key = os.getenv("OPENAI_API_KEY") if provider == "openai" else os.getenv("GROQ_API_KEY")
    data = await audio.read()
    if not data:
        raise HTTPException(422, "The recording was empty")
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(413, "Recording exceeds the 12 MB limit")
    if provider == "demo" or not api_key:
        raise HTTPException(503, "Cloud transcription is not configured. Browser Speech Recognition or text commands remain available.")
    endpoint = "https://api.groq.com/openai/v1/audio/transcriptions" if provider == "groq" else "https://api.openai.com/v1/audio/transcriptions"
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": (audio.filename or "kitchen-command.webm", data, audio.content_type or "audio/webm")},
                data={"model": os.getenv("TRANSCRIPTION_MODEL", "whisper-1"), "language": language.split("-")[0], "response_format": "json"},
            )
    except httpx.HTTPError as error:
        raise HTTPException(503, "Transcription provider is unavailable. Try again or use text input.") from error
    if response.status_code >= 400:
        detail = response.json().get("error", {}).get("message", "Transcription provider rejected the recording.")
        raise HTTPException(502, detail)
    payload = response.json()
    transcript = (payload.get("text") or "").strip()
    if not transcript:
        raise HTTPException(422, "No speech was detected in the recording.")
    return {"provider": provider, "language": language, "status": "transcribed", "transcript": transcript}


@app.post("/api/voice/command")
async def voice_command(payload: CommandRequest, db: Session = Depends(get_db)) -> dict:
    parsed = enrich_item(db, parse_command(payload.transcript, payload.language, payload.command_id), payload.transcript)
    if db.scalar(select(ActivityLog).where(ActivityLog.command_id == parsed.command_id)):
        return {"ok": True, "duplicate": True, "message": "Command already processed.", "command": parsed.model_dump()}
    if parsed.confidence < 0.75 or parsed.intent == "UNKNOWN":
        raise HTTPException(422, "I could not confidently understand that command. Try including the order number and item name.")
    if parsed.intent in {"SHOW_ORDERS", "SHOW_DELAYED", "SHOW_STATION_ORDERS"}:
        result = {"orders": orders(None, db) if parsed.intent == "SHOW_ORDERS" else [], "stations": stations(db) if parsed.intent == "SHOW_STATION_ORDERS" else [], "delayed": [{"order_id": i.order_id, "item": i.menu_item.name} for i in db.scalars(select(OrderItem)).all() if is_delayed(i)] if parsed.intent == "SHOW_DELAYED" else []}
        log(db, parsed, "Query completed.", payload.transcript, parsed.item_name, payload.voice_based)
        db.commit()
        return {"ok": True, "message": "Query completed.", "data": result, "command": parsed.model_dump()}
    order_ids = extract_order_ids(payload.transcript)
    if len(order_ids) > 1:
        raise HTTPException(422, "Please specify exactly one order number.")
    if parsed.order_id is None:
        raise HTTPException(422, "Please specify an order number.")
    if parsed.order_id < 100 or parsed.order_id > 99999:
        raise HTTPException(422, "Order numbers must be between 100 and 99999.")

    order = db.get(Order, parsed.order_id)
    created = False
    requested_item = None
    cancel_targets: list[OrderItem] = []
    cancel_quantity = 0

    if parsed.intent == "ADD_ITEM":
        mentioned = find_mentioned_items(db, payload.transcript)
        if not mentioned:
            raise HTTPException(422, "Please name one menu item to add.")
        if len(mentioned) > 1:
            raise HTTPException(422, "Please name only one menu item at a time.")
        requested_item = mentioned[0]
        parsed.item_name = requested_item.name
        if parsed.quantity is None:
            raise HTTPException(422, "Please specify how many items to add.")
        if parsed.quantity < 1 or parsed.quantity > 50:
            raise HTTPException(422, "Quantity must be between 1 and 50.")
        if not requested_item.available:
            raise HTTPException(404, "That menu item is unavailable.")
        if order is None:
            order = Order(id=parsed.order_id, customer_ref="Voice · New ticket", priority="NORMAL")
            db.add(order)
            created = True
    elif parsed.intent == "CANCEL_ITEM":
        if order is None:
            raise HTTPException(404, f"Order {parsed.order_id} was not found.")
        mentioned = find_mentioned_items(db, payload.transcript)
        if not mentioned:
            raise HTTPException(422, "Please name the item to cancel. To cancel the whole order, say 'cancel the entire order'.")
        if len(mentioned) > 1:
            raise HTTPException(422, "Please name only one item to cancel at a time.")
        parsed.item_name = mentioned[0].name
        cancel_targets = [
            item for item in order.items
            if item.menu_item_id == mentioned[0].id and item.status in {"PENDING", "PREPARING"}
        ]
        available_quantity = sum(item.quantity for item in cancel_targets)
        if not available_quantity:
            raise HTTPException(404, "No cancellable matching item was found on that order.")
        cancel_quantity = parsed.quantity or available_quantity
        if cancel_quantity > available_quantity:
            raise HTTPException(409, f"Only {available_quantity} {parsed.item_name} can be cancelled from order {order.id}.")
    elif parsed.intent == "CANCEL_ORDER":
        if order is None:
            raise HTTPException(404, f"Order {parsed.order_id} was not found.")
        cancel_targets = [item for item in order.items if item.status in {"PENDING", "PREPARING", "READY"}]
        if not cancel_targets:
            raise HTTPException(404, "No cancellable items were found on that order.")
    elif order is None:
        raise HTTPException(404, f"Order {parsed.order_id} was not found.")

    if parsed.intent in {"CANCEL_ITEM", "CANCEL_ORDER"} and not payload.confirmed:
        description = f"{cancel_quantity} {parsed.item_name}" if parsed.intent == "CANCEL_ITEM" else f"the active items in order {parsed.order_id}"
        return {"ok": False, "requires_confirmation": True, "message": f"Are you sure you want to cancel {description}?", "command": parsed.model_dump()}

    if parsed.intent == "ADD_ITEM":
        order.items.append(OrderItem(menu_item=requested_item, quantity=parsed.quantity))
        message = f"Added {parsed.quantity} {requested_item.name} to order {order.id}."
    elif parsed.intent == "CANCEL_ITEM":
        remaining_to_cancel = cancel_quantity
        for target in cancel_targets:
            amount = min(target.quantity, remaining_to_cancel)
            if amount == target.quantity:
                target.status = "CANCELLED"
            else:
                target.quantity -= amount
            remaining_to_cancel -= amount
            if remaining_to_cancel == 0:
                break
        message = f"Cancelled {cancel_quantity} {parsed.item_name} from order {order.id}."
    elif parsed.intent == "CANCEL_ORDER":
        for target in cancel_targets:
            target.status = "CANCELLED"
        message = f"Cancelled the active items in order {order.id}."
    else:
        eligible = {"MARK_COLLECTED": {"READY"}, "MARK_READY": {"PENDING", "PREPARING"}, "MARK_PREPARING": {"PENDING"}}
        targets = [i for i in order.items if (parsed.item_name is None or i.menu_item.name == parsed.item_name) and i.status in eligible.get(parsed.intent, {"PENDING", "PREPARING"})]
        if not targets:
            raise HTTPException(404, "No editable matching item was found on that order.")
        if parsed.intent in {"MARK_READY", "MARK_PREPARING", "MARK_COLLECTED"}:
            desired = {"MARK_READY": "READY", "MARK_PREPARING": "PREPARING", "MARK_COLLECTED": "COMPLETED"}[parsed.intent]
            for target in targets:
                if desired == "COMPLETED" and target.status != "READY":
                    raise HTTPException(409, "Only ready items can be collected.")
                target.status = desired
            message = f"Marked order {order.id} ready." if parsed.intent == "MARK_READY" else f"Marked order {order.id} collected." if parsed.intent == "MARK_COLLECTED" else f"Marked order {order.id} preparing."
        elif parsed.intent == "SET_PRIORITY":
            order.priority = parsed.priority or ("URGENT" if any(word in payload.transcript.lower() for word in ("urgent", "rush")) else "NORMAL")
            message = f"Order {order.id} priority set to {order.priority.lower()}."
        else:
            raise HTTPException(422, "That command is not supported for an order.")
    log(db, parsed, message, payload.transcript, parsed.item_name, payload.voice_based)
    db.commit()
    await broadcast({"event": "ORDER_CREATED" if created else "ORDER_UPDATED", "order_id": order.id, "timestamp": datetime.now(timezone.utc).isoformat()})
    return {"ok": True, "message": message, "order": serialize_order(order), "command": parsed.model_dump()}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        clients.discard(websocket)
