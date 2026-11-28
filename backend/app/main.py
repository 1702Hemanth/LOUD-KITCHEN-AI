from collections import Counter
from datetime import datetime, timedelta, timezone
import os
import re
import secrets
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile, File, Form, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session
import httpx

from .database import ActivityLog, MenuItem, Order, OrderItem, Restaurant, SessionLocal, User, get_db, init_db, password_hash, verify_password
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
clients: dict[WebSocket, int] = {}
init_db()
sessions: dict[str, dict] = {}
login_attempts: dict[str, list[datetime]] = {}


@app.on_event("startup")
def startup() -> None:
    init_db()


async def broadcast(event: dict, restaurant_id: int | None = None) -> None:
    stale = []
    for client, client_restaurant_id in list(clients.items()):
        if restaurant_id is not None and client_restaurant_id != restaurant_id:
            continue
        try:
            await client.send_json(event)
        except Exception:
            stale.append(client)
    for client in stale:
        clients.pop(client, None)


def current_user(db: Session, authorization: str = Header(default=""), restaurant_slug: str | None = None) -> dict:
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Authentication required")
    session = sessions.get(token)
    if session and datetime.now(timezone.utc) - session["created"] <= timedelta(minutes=480):
        if "restaurant_id" not in session:
            default = db.scalar(select(Restaurant).where(Restaurant.slug == "default"))
            session["restaurant_id"] = default.id if default else 1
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
    raw_metadata = payload.get("user_metadata")
    metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
    raw_app_metadata = payload.get("app_metadata")
    app_metadata = raw_app_metadata if isinstance(raw_app_metadata, dict) else {}
    raw_email = payload.get("email")
    email = raw_email.strip().lower() if isinstance(raw_email, str) else ""
    if not email:
        raise HTTPException(401, "Authenticated account has no email address")

    matches = db.scalars(select(User).where(func.lower(User.email) == email)).all()
    restaurant_id_hint = app_metadata.get("restaurant_id")
    if restaurant_id_hint is not None:
        if isinstance(restaurant_id_hint, bool) or not isinstance(restaurant_id_hint, (int, str)):
            raise HTTPException(401, "Invalid restaurant association")
        try:
            tenant_id = int(restaurant_id_hint)
        except (TypeError, ValueError):
            raise HTTPException(401, "Invalid restaurant association")
        user = next((match for match in matches if match.restaurant_id == tenant_id), None)
        if not user:
            raise HTTPException(401, "This account is not associated with the selected restaurant")
        selected_slug = restaurant_slug or app_metadata.get("restaurant_slug") or metadata.get("restaurant_slug")
        if selected_slug:
            selected = db.scalar(
                select(Restaurant).where(Restaurant.slug == str(selected_slug).strip().lower())
            )
            if not selected or selected.id != user.restaurant_id:
                raise HTTPException(401, "This account is not associated with the selected restaurant")
    else:
        selected_slug = restaurant_slug or app_metadata.get("restaurant_slug") or metadata.get("restaurant_slug")
        user = None
        if selected_slug:
            normalized_slug = re.sub(
                r"[^a-z0-9]+", "-", str(selected_slug).strip().lower()
            ).strip("-")
            if not normalized_slug:
                raise HTTPException(401, "Invalid restaurant association")
            restaurant = db.scalar(
                select(Restaurant).where(Restaurant.slug == normalized_slug)
            )
            if restaurant:
                user = next(
                    (match for match in matches if match.restaurant_id == restaurant.id),
                    None,
                )
                if not user:
                    raise HTTPException(401, "This account is not associated with the selected restaurant")
            elif matches:
                raise HTTPException(401, "This account is not associated with the selected restaurant")
            else:
                raw_name = metadata.get("name")
                raw_restaurant_name = metadata.get("restaurant_name")
                name = raw_name.strip() if isinstance(raw_name, str) else ""
                restaurant_name = (
                    raw_restaurant_name.strip()
                    if isinstance(raw_restaurant_name, str)
                    else ""
                )
                if not (2 <= len(name) <= 120) or not (2 <= len(restaurant_name) <= 120):
                    raise HTTPException(401, "Restaurant onboarding details are incomplete")
                restaurant = Restaurant(
                    restaurant_name=restaurant_name,
                    slug=normalized_slug,
                    contact_email=email,
                    status="ACTIVE",
                )
                db.add(restaurant)
                db.flush()
                user = User(
                    restaurant_id=restaurant.id,
                    email=email,
                    name=name,
                    role="HEAD_CHEF",
                    password_hash=password_hash(secrets.token_urlsafe(32)),
                )
                db.add(user)
                db.commit()
                db.refresh(user)
        elif len(matches) == 1:
            user = matches[0]
        elif len(matches) > 1:
            raise HTTPException(409, "Multiple restaurant accounts match this email. Provide a restaurant slug.")
        else:
            raise HTTPException(401, "Restaurant association is required")

    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "restaurant_id": user.restaurant_id,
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
    restaurant_name = payload.restaurant_name.strip()
    slug = re.sub(
        r"[^a-z0-9]+",
        "-",
        (payload.restaurant_slug or restaurant_name).strip().lower(),
    ).strip("-")
    if not slug:
        raise HTTPException(422, "Enter a valid restaurant name")
    is_default_signup = slug == "default" or (
        not payload.restaurant_slug and restaurant_name.lower() == "my restaurant"
    )
    restaurant = db.scalar(select(Restaurant).where(Restaurant.slug == slug))
    if is_default_signup:
        restaurant = db.scalar(select(Restaurant).where(Restaurant.slug == "default"))
    elif restaurant:
        raise HTTPException(409, "A restaurant with that slug already exists")
    if not restaurant:
        restaurant = Restaurant(
            restaurant_name=restaurant_name,
            slug=slug,
            contact_email=email,
            status="ACTIVE",
        )
        db.add(restaurant)
        db.flush()
    if db.scalar(select(User).where(User.restaurant_id == restaurant.id, User.email == email)):
        raise HTTPException(409, "An account already exists for this email")
    signup_role = "STATION_COOK" if is_default_signup else "HEAD_CHEF"
    user = User(restaurant_id=restaurant.id, email=email, name=payload.name.strip(), role=signup_role, password_hash=password_hash(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    token = secrets.token_urlsafe(32)
    sessions[token] = {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "restaurant_id": restaurant.id, "created": datetime.now(timezone.utc)}
    return {"token": token, "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "restaurant_id": restaurant.id, "restaurant": {"id": restaurant.id, "name": restaurant.restaurant_name, "slug": restaurant.slug}}}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    email = payload.email.strip().lower()
    now = datetime.now(timezone.utc)
    attempts = [t for t in login_attempts.get(email, []) if now - t < timedelta(minutes=15)]
    login_attempts[email] = attempts
    if len(attempts) >= 5:
        raise HTTPException(429, "Too many login attempts. Wait 15 minutes.")
    statement = select(User).where(User.email == email)
    if payload.restaurant_slug:
        restaurant = db.scalar(select(Restaurant).where(Restaurant.slug == payload.restaurant_slug.strip().lower()))
        if not restaurant:
            raise HTTPException(404, "Restaurant not found")
        statement = statement.where(User.restaurant_id == restaurant.id)
    matches = db.scalars(statement).all()
    if not payload.restaurant_slug and len(matches) > 1:
        raise HTTPException(409, "Multiple restaurant accounts match this email. Provide your restaurant slug.")
    user = matches[0] if matches else None
    if not user or not verify_password(payload.password, user.password_hash):
        attempts.append(now)
        raise HTTPException(401, "Invalid email or password")
    token = secrets.token_urlsafe(32)
    sessions[token] = {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "restaurant_id": user.restaurant_id, "created": now}
    login_attempts[email] = []
    restaurant = db.get(Restaurant, user.restaurant_id)
    return {"token": token, "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role, "restaurant_id": user.restaurant_id, "restaurant": {"id": restaurant.id, "name": restaurant.restaurant_name, "slug": restaurant.slug} if restaurant else None}}


@app.get("/api/auth/session")
def session(
    authorization: str = Header(default=""),
    restaurant_slug: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    user = current_user(db, authorization, restaurant_slug)
    restaurant = db.get(Restaurant, user["restaurant_id"])
    return {"user": {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"], "restaurant_id": user["restaurant_id"], "restaurant": {"id": restaurant.id, "name": restaurant.restaurant_name, "slug": restaurant.slug} if restaurant else None}}


@app.post("/api/auth/logout")
def logout(authorization: str = Header(default="")) -> dict:
    sessions.pop(authorization.removeprefix("Bearer ").strip(), None)
    return {"status": "logged_out"}


@app.get("/api/menu")
def menu(db: Session = Depends(get_db), authorization: str = Header(default="")) -> list[dict]:
    user = current_user(db, authorization)
    statement = select(MenuItem).where(MenuItem.restaurant_id == user["restaurant_id"]).order_by(MenuItem.category, MenuItem.name)
    return [{"id": i.id, "name": i.name, "category": i.category, "price": i.price, "station": i.station, "available": i.available, "prep_minutes": i.prep_minutes} for i in db.scalars(statement).all()]


@app.post("/api/menu")
async def create_menu_item(payload: MenuItemCreate, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    if db.scalar(select(MenuItem).where(MenuItem.restaurant_id == user["restaurant_id"], MenuItem.name.ilike(payload.name.strip()))):
        raise HTTPException(409, "A menu item with that name already exists")
    item = MenuItem(
        restaurant_id=user["restaurant_id"],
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
    await broadcast({"event": "MENU_UPDATED", "item_id": item.id, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return {"id": item.id, "name": item.name, "category": item.category, "price": item.price, "station": item.station, "available": item.available, "prep_minutes": item.prep_minutes}


@app.patch("/api/menu/{item_id}")
async def edit_menu_item(item_id: int, payload: MenuItemUpdate, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    item = db.scalar(select(MenuItem).where(MenuItem.id == item_id, MenuItem.restaurant_id == user["restaurant_id"]))
    if not item:
        raise HTTPException(404, "Menu item not found")
    changes = payload.model_dump(exclude_none=True)
    if "name" in changes:
        duplicate = db.scalar(select(MenuItem).where(MenuItem.restaurant_id == user["restaurant_id"], MenuItem.name.ilike(changes["name"].strip()), MenuItem.id != item_id))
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
    await broadcast({"event": "MENU_UPDATED", "item_id": item.id, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return {"id": item.id, "name": item.name, "category": item.category, "price": item.price, "station": item.station, "available": item.available, "prep_minutes": item.prep_minutes}


@app.get("/api/orders")
def orders(status: str | None = None, db: Session = Depends(get_db), authorization: str = Header(default="")) -> list[dict]:
    user = current_user(db, authorization)
    statement = select(Order).where(Order.restaurant_id == user["restaurant_id"]).order_by(Order.created_at.desc())
    result = [serialize_order(o) for o in db.scalars(statement).all()]
    return [o for o in result if status is None or o["status"] == status]


@app.post("/api/orders")
async def create_order(payload: OrderCreate, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    highest = db.scalar(select(func.max(Order.order_number)).where(Order.restaurant_id == user["restaurant_id"]))
    order = Order(restaurant_id=user["restaurant_id"], order_number=(highest or 100) + 1, customer_ref=payload.customer_ref, priority=payload.priority)
    for requested in payload.items:
        item = find_item(db, requested.get("name"), user["restaurant_id"])
        quantity = requested.get("quantity", 1)
        if not item:
            raise HTTPException(404, f"Menu item not found: {requested.get('name')}")
        if not isinstance(quantity, int) or quantity < 1:
            raise HTTPException(422, "Quantity must be a positive integer")
        order.items.append(OrderItem(restaurant_id=user["restaurant_id"], menu_item=item, quantity=quantity))
    db.add(order)
    db.commit()
    db.refresh(order)
    await broadcast({"event": "ORDER_CREATED", "order_id": order.order_number, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return serialize_order(order)


@app.patch("/api/orders/{order_id}/priority")
async def update_priority(order_id: int, payload: PriorityUpdate, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    order = db.scalar(select(Order).where(Order.order_number == order_id, Order.restaurant_id == user["restaurant_id"]))
    if not order:
        raise HTTPException(404, "Order not found")
    order.priority = payload.priority
    db.add(ActivityLog(restaurant_id=user["restaurant_id"], command_id=f"priority-{order_id}-{secrets.token_hex(4)}", action="SET_PRIORITY", transcript=f"Priority set to {payload.priority}", order_id=order_id, result=f"Order {order_id} priority set to {payload.priority}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_UPDATED", "order_id": order_id, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return serialize_order(order)


@app.patch("/api/orders/{order_id}/items/{item_id}")
async def update_item(order_id: int, item_id: int, payload: StatusUpdate, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER", "STATION_COOK"})
    order = db.scalar(select(Order).where(Order.order_number == order_id, Order.restaurant_id == user["restaurant_id"]))
    if not order:
        raise HTTPException(404, "Order not found")
    item = db.scalar(select(OrderItem).where(OrderItem.id == item_id, OrderItem.order_id == order.id, OrderItem.restaurant_id == user["restaurant_id"]))
    if not item:
        raise HTTPException(404, "Order item not found")
    if item.status == "CANCELLED":
        raise HTTPException(409, "Cannot modify cancelled item")
    allowed = {"PENDING": {"PREPARING", "READY"}, "PREPARING": {"READY"}, "READY": {"COMPLETED"}, "COMPLETED": set()}
    if payload.status not in allowed.get(item.status, set()):
        raise HTTPException(409, f"Cannot move {item.status.lower()} item to {payload.status.lower()}")
    item.status = payload.status
    db.add(ActivityLog(restaurant_id=user["restaurant_id"], command_id=f"status-{item.id}-{secrets.token_hex(4)}", action="UPDATE_ITEM_STATUS", transcript=f"Moved {item.menu_item.name} to {payload.status}", order_id=order_id, item_name=item.menu_item.name, result=f"{item.menu_item.name} moved to {payload.status.lower()}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_ITEM_UPDATED", "order_id": order_id, "station": item.menu_item.station, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return serialize_order(item.order)


@app.post("/api/orders/{order_id}/cancel")
async def cancel_order(order_id: int, payload: CancellationRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    order = db.scalar(select(Order).where(Order.order_number == order_id, Order.restaurant_id == user["restaurant_id"]))
    if not order:
        raise HTTPException(404, "Order not found")
    cancellable = [item for item in order.items if item.status in {"PENDING", "PREPARING", "READY"}]
    if not cancellable:
        raise HTTPException(409, "Order has no cancellable items")
    for item in cancellable:
        item.status = "CANCELLED"
    reason = payload.reason.strip() or "Staff cancellation"
    db.add(ActivityLog(restaurant_id=user["restaurant_id"], command_id=f"cancel-order-{order_id}-{secrets.token_hex(4)}", action="CANCEL_ORDER", transcript=reason, order_id=order_id, item_name=None, result=f"Cancelled order: {reason}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_CANCELLED", "order_id": order_id, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return serialize_order(order)


@app.post("/api/orders/{order_id}/items/{item_id}/cancel")
async def cancel_item(order_id: int, item_id: int, payload: CancellationRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER", "STATION_COOK"})
    order = db.scalar(select(Order).where(Order.order_number == order_id, Order.restaurant_id == user["restaurant_id"]))
    if not order:
        raise HTTPException(404, "Order not found")
    item = db.scalar(select(OrderItem).where(OrderItem.id == item_id, OrderItem.order_id == order.id, OrderItem.restaurant_id == user["restaurant_id"]))
    if not item:
        raise HTTPException(404, "Order item not found")
    if item.status == "READY":
        raise HTTPException(409, "A ready item cannot be cancelled")
    if item.status == "CANCELLED":
        raise HTTPException(409, "Item is already cancelled")
    item.status = "CANCELLED"
    reason = payload.reason.strip() or "Staff cancellation"
    db.add(ActivityLog(restaurant_id=user["restaurant_id"], command_id=f"cancel-item-{item.id}-{secrets.token_hex(4)}", action="CANCEL_ITEM", transcript=reason, order_id=order_id, item_name=item.menu_item.name, result=f"Cancelled {item.menu_item.name}: {reason}", voice_based=False))
    db.commit()
    await broadcast({"event": "ORDER_ITEM_CANCELLED", "order_id": order_id, "item_id": item_id, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return serialize_order(item.order)


@app.patch("/api/menu/{item_id}/availability")
async def update_menu_availability(item_id: int, payload: MenuAvailabilityUpdate, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    item = db.scalar(select(MenuItem).where(MenuItem.id == item_id, MenuItem.restaurant_id == user["restaurant_id"]))
    if not item:
        raise HTTPException(404, "Menu item not found")
    item.available = payload.available
    db.add(ActivityLog(restaurant_id=user["restaurant_id"], command_id=f"menu-{item.id}-{secrets.token_hex(4)}", action="UPDATE_MENU_AVAILABILITY", transcript=f"{item.name} availability changed", item_name=item.name, result=f"{item.name} marked {'available' if item.available else 'unavailable'}", voice_based=False))
    db.commit()
    await broadcast({"event": "MENU_UPDATED", "item_id": item_id, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return {"id": item.id, "name": item.name, "available": item.available}


@app.post("/api/demo/order")
async def create_demo_order(payload: DemoOrderRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER", "STATION_COOK"})
    menu = db.scalars(select(MenuItem).where(MenuItem.restaurant_id == user["restaurant_id"], MenuItem.available == True)).all()
    if len(menu) < 2:
        raise HTTPException(409, "No available menu items")
    highest = db.scalar(select(func.max(Order.order_number)).where(Order.restaurant_id == user["restaurant_id"]))
    next_id = (highest or 110) + 1
    selected = menu[(next_id * 7) % len(menu)], menu[(next_id * 11) % len(menu)]
    order = Order(order_number=next_id, restaurant_id=user["restaurant_id"], customer_ref=f"{payload.source} · New arrival", priority="URGENT" if payload.source != "DINE-IN" else "NORMAL")
    order.items = [OrderItem(restaurant_id=user["restaurant_id"], menu_item=selected[0], quantity=1), OrderItem(restaurant_id=user["restaurant_id"], menu_item=selected[1], quantity=1)]
    db.add(order)
    db.commit()
    db.refresh(order)
    await broadcast({"event": "DEMO_ORDER_CREATED", "order_id": order.order_number, "source": payload.source, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return serialize_order(order)


@app.post("/api/demo/reset")
def reset_demo(db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    for item in db.scalars(select(ActivityLog).where(ActivityLog.restaurant_id == user["restaurant_id"])).all():
        db.delete(item)
    for item in db.scalars(select(OrderItem).where(OrderItem.restaurant_id == user["restaurant_id"])).all():
        db.delete(item)
    for item in db.scalars(select(Order).where(Order.restaurant_id == user["restaurant_id"])).all():
        db.delete(item)
    db.commit()
    db.add_all([
        Order(order_number=101, restaurant_id=user["restaurant_id"], customer_ref="Table 4", priority="URGENT"),
    ])
    db.commit()
    return {"status": "reset", "message": "Restaurant orders and activity cleared; one empty order created."}


@app.get("/api/stations")
def stations(db: Session = Depends(get_db), authorization: str = Header(default="")) -> list[dict]:
    user = current_user(db, authorization)
    items = db.scalars(select(OrderItem).join(OrderItem.menu_item).where(OrderItem.restaurant_id == user["restaurant_id"])).all()
    return [{"name": station, "active_items": sum(i.status not in {"READY", "CANCELLED"} and i.menu_item.station == station for i in items), "delayed_items": sum(is_delayed(i) and i.menu_item.station == station for i in items), "items": [{"order_id": i.order.order_number, "name": i.menu_item.name, "quantity": i.quantity, "status": i.status, "priority": i.order.priority} for i in items if i.menu_item.station == station and i.status not in {"READY", "CANCELLED"}]} for station in STATIONS]


@app.get("/api/activity")
def activity(db: Session = Depends(get_db), authorization: str = Header(default="")) -> list[dict]:
    user = current_user(db, authorization)
    statement = select(ActivityLog).where(ActivityLog.restaurant_id == user["restaurant_id"]).order_by(ActivityLog.created_at.desc()).limit(50)
    return [{"id": a.id, "command_id": a.command_id, "action": a.action, "transcript": a.transcript, "order_id": a.order_id, "item_name": a.item_name, "result": a.result, "voice_based": a.voice_based, "created_at": a.created_at.isoformat()} for a in db.scalars(statement).all()]


@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    order_list = db.scalars(select(Order).where(Order.restaurant_id == user["restaurant_id"])).all()
    items = [item for order in order_list for item in order.items]
    completed = sum(order_status(o) == "COMPLETED" for o in order_list)
    delayed = sum(is_delayed(i) for i in items)
    avg = sum((i.menu_item.prep_minutes for i in items if i.status == "READY"), 0) / max(1, sum(i.status == "READY" for i in items))
    return {"total_orders": len(order_list), "completed_orders": completed, "pending_orders": sum(order_status(o) == "PENDING" for o in order_list), "preparing_orders": sum(order_status(o) == "PREPARING" for o in order_list), "delayed_items": delayed, "average_prep_minutes": round(avg, 1), "status_breakdown": dict(Counter(order_status(o) for o in order_list)), "station_workload": {station: sum(i.menu_item.station == station and i.status not in {"READY", "CANCELLED"} for i in items) for station in STATIONS}, "priority_breakdown": dict(Counter(o.priority for o in order_list))}


@app.post("/api/voice/parse", response_model=ParsedCommand)
def voice_parse(payload: CommandRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> ParsedCommand:
    user = current_user(db, authorization)
    parsed = enrich_item(db, parse_command(payload.transcript, payload.language, payload.command_id), payload.transcript, user["restaurant_id"])
    return parsed


@app.post("/api/voice/transcribe")
async def transcribe_audio(
    audio: UploadFile = File(...),
    language: str = Form("en-IN"),
    db: Session = Depends(get_db),
    authorization: str = Header(default=""),
):
    current_user(db, authorization)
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
async def voice_command(payload: CommandRequest, db: Session = Depends(get_db), authorization: str = Header(default="")) -> dict:
    user = current_user(db, authorization)
    parsed = enrich_item(db, parse_command(payload.transcript, payload.language, payload.command_id), payload.transcript, user["restaurant_id"])
    if parsed.confidence < 0.75 or parsed.intent == "UNKNOWN":
        raise HTTPException(422, "I could not confidently understand that command. Try including the order number and item name.")
    if parsed.intent in {"CANCEL_ORDER", "SET_PRIORITY"}:
        require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER"})
    elif parsed.intent in {
        "CANCEL_ITEM",
        "MARK_PREPARING",
        "MARK_READY",
        "MARK_COLLECTED",
    }:
        require_role(user, {"HEAD_CHEF", "KITCHEN_MANAGER", "STATION_COOK"})
    if db.scalar(select(ActivityLog).where(ActivityLog.restaurant_id == user["restaurant_id"], ActivityLog.command_id == parsed.command_id)):
        return {"ok": True, "duplicate": True, "message": "Command already processed.", "command": parsed.model_dump()}
    if parsed.intent == "NAVIGATE":
        if not parsed.destination:
            raise HTTPException(422, "I could not determine which page to open.")
        log(db, parsed, f"Navigated to {parsed.destination}.", payload.transcript, parsed.item_name, payload.voice_based, user["restaurant_id"])
        db.commit()
        return {"ok": True, "message": f"Opened {parsed.destination}.", "navigation": {"page": parsed.destination}, "command": parsed.model_dump()}
    if parsed.intent in {"SHOW_ORDERS", "SHOW_DELAYED", "SHOW_STATION_ORDERS"}:
        tenant_orders = db.scalars(select(Order).where(Order.restaurant_id == user["restaurant_id"]).order_by(Order.created_at.desc())).all()
        tenant_items = db.scalars(select(OrderItem).where(OrderItem.restaurant_id == user["restaurant_id"])).all()
        result = {"orders": [serialize_order(o) for o in tenant_orders] if parsed.intent == "SHOW_ORDERS" else [], "stations": stations(db, authorization) if parsed.intent == "SHOW_STATION_ORDERS" else [], "delayed": [{"order_id": i.order.order_number, "item": i.menu_item.name} for i in tenant_items if is_delayed(i)] if parsed.intent == "SHOW_DELAYED" else []}
        log(db, parsed, "Query completed.", payload.transcript, parsed.item_name, payload.voice_based, user["restaurant_id"])
        db.commit()
        return {"ok": True, "message": "Query completed.", "data": result, "command": parsed.model_dump()}
    order_ids = extract_order_ids(payload.transcript)
    if len(order_ids) > 1:
        raise HTTPException(422, "Please specify exactly one order number.")
    if parsed.order_id is None:
        raise HTTPException(422, "Please specify an order number.")
    if parsed.order_id < 100 or parsed.order_id > 99999:
        raise HTTPException(422, "Order numbers must be between 100 and 99999.")

    order = db.scalar(select(Order).where(Order.order_number == parsed.order_id, Order.restaurant_id == user["restaurant_id"]))
    created = False
    requested_item = None
    cancel_targets: list[OrderItem] = []
    cancel_quantity = 0

    if parsed.intent == "ADD_ITEM":
        mentioned = find_mentioned_items(db, payload.transcript, user["restaurant_id"])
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
            order = Order(order_number=parsed.order_id, restaurant_id=user["restaurant_id"], customer_ref="Voice · New ticket", priority="NORMAL")
            db.add(order)
            created = True
    elif parsed.intent == "CANCEL_ITEM":
        if order is None:
            raise HTTPException(404, f"Order {parsed.order_id} was not found.")
        mentioned = find_mentioned_items(db, payload.transcript, user["restaurant_id"])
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
            raise HTTPException(409, f"Only {available_quantity} {parsed.item_name} can be cancelled from order {order.order_number}.")
    elif parsed.intent == "CANCEL_ORDER":
        if order is None:
            raise HTTPException(404, f"Order {parsed.order_id} was not found.")
        cancel_targets = [item for item in order.items if item.status in {"PENDING", "PREPARING", "READY"}]
        if not cancel_targets:
            raise HTTPException(404, "No cancellable items were found on that order.")
    elif order is None:
        raise HTTPException(404, f"Order {parsed.order_id} was not found.")

    if parsed.intent in {"CANCEL_ITEM", "CANCEL_ORDER"} and not payload.confirmed:
        description = f"{cancel_quantity} {parsed.item_name}" if parsed.intent == "CANCEL_ITEM" else f"the active items in order {order.order_number}"
        return {"ok": False, "requires_confirmation": True, "message": f"Are you sure you want to cancel {description}?", "command": parsed.model_dump()}

    if parsed.intent == "ADD_ITEM":
        order.items.append(OrderItem(restaurant_id=user["restaurant_id"], menu_item=requested_item, quantity=parsed.quantity))
        message = f"Added {parsed.quantity} {requested_item.name} to order {order.order_number}."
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
        message = f"Cancelled {cancel_quantity} {parsed.item_name} from order {order.order_number}."
    elif parsed.intent == "CANCEL_ORDER":
        for target in cancel_targets:
            target.status = "CANCELLED"
        message = f"Cancelled the active items in order {order.order_number}."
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
            message = f"Marked order {order.order_number} ready." if parsed.intent == "MARK_READY" else f"Marked order {order.order_number} collected." if parsed.intent == "MARK_COLLECTED" else f"Marked order {order.order_number} preparing."
        elif parsed.intent == "SET_PRIORITY":
            order.priority = parsed.priority or ("URGENT" if any(word in payload.transcript.lower() for word in ("urgent", "rush")) else "NORMAL")
            message = f"Order {order.order_number} priority set to {order.priority.lower()}."
        else:
            raise HTTPException(422, "That command is not supported for an order.")
    log(db, parsed, message, payload.transcript, parsed.item_name, payload.voice_based, user["restaurant_id"])
    db.commit()
    await broadcast({"event": "ORDER_CREATED" if created else "ORDER_UPDATED", "order_id": order.order_number, "timestamp": datetime.now(timezone.utc).isoformat()}, user["restaurant_id"])
    return {"ok": True, "message": message, "order": serialize_order(order), "command": parsed.model_dump()}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    token = websocket.query_params.get("token", "")
    if not token:
        await websocket.close(code=1008)
        return
    with SessionLocal() as db:
        try:
            user = current_user(db, f"Bearer {token}")
        except HTTPException:
            await websocket.close(code=1008)
            return
        restaurant_id = user.get("restaurant_id")
    if not restaurant_id:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    clients[websocket] = restaurant_id
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        clients.pop(websocket, None)
