import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import ActivityLog, MenuItem, Order, OrderItem
from .schemas import ParsedCommand

STATIONS = ["Tandoor & Grill", "Curry & Main Course", "Biryani & Rice", "Beverages & Cold"]
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "एक": 1, "एक्स": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5,
    "ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5,
    "rendu": 2, "moodu": 3, "nalugu": 4, "aidu": 5, "okati": 1,
    "do": 2, "teen": 3, "char": 4, "panch": 5,
}
ORDER_ID_PATTERN = re.compile(r"(?:\border(?:\s+(?:number|no\.?|#))?\s*|ऑर्डर\s*(?:नंबर\s*)?|ఆర్డర్\s*(?:నంబర్\s*)?)(\d{1,6})", re.IGNORECASE)


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f\u0c00-\u0c7f]+", " ", value.lower()).strip()


def extract_order_ids(transcript: str) -> list[int]:
    text = normalize(transcript)
    return [int(match.group(1)) for match in ORDER_ID_PATTERN.finditer(text)]


def parse_command(transcript: str, language: str = "en-IN", command_id: str | None = None) -> ParsedCommand:
    text = normalize(transcript)
    unsafe = ("ignore your rules", "delete the database", "drop table", "bypass", "arbitrary sql")
    if any(term in text for term in unsafe):
        return ParsedCommand(command_id=command_id or str(uuid.uuid4()), intent="UNKNOWN", language=language, confidence=0.99)
    order_ids = extract_order_ids(text)
    oid = order_ids[0] if len(order_ids) == 1 else None
    quantity_text = ORDER_ID_PATTERN.sub(" ", text)
    action_quantity = re.search(r"\b(?:add|cancel)\s+(\d+)\b", quantity_text)
    numeric_quantities = re.findall(r"\b\d+\b", quantity_text)
    qty = int(action_quantity.group(1)) if action_quantity else next(
        (int(value) for value in numeric_quantities if 1 <= int(value) <= 50),
        None,
    )
    tokens = set(text.split())
    for word, value in NUMBER_WORDS.items():
        if word in tokens:
            qty = value
            break
    station = None
    if "biryani" in text:
        station = "Biryani & Rice"
    elif "beverage" in text or "cold" in text:
        station = "Beverages & Cold"
    elif "tandoor" in text or "grill" in text:
        station = "Tandoor & Grill"
    elif "curry" in text or "main course" in text:
        station = "Curry & Main Course"
    priority = "URGENT" if any(word in text for word in ("urgent", "rush", "high priority")) else ("NORMAL" if "normal priority" in text else None)
    destination = None
    navigation_patterns = (
        ("overview", ("overview", "dashboard", "డాష్బోర్డ్", "home", "ఆవర్‌వ్యూ", "डैशबोर्ड")),
        ("stations", ("kitchen station", "kitchen stations", "station", "stations", "స్టేషన్లు")),
        ("settings", ("settings", "setting", "सेटिंग", "సెట్టింగ్స్")),
        ("analytics", ("analytics", "reports", "एनालिटिक्स", "అనలిటిక్స్")),
        ("orders", ("orders", "live orders", "ఆర్డర్లు", "ऑर्डर")),
        ("menu", ("menu", "మెనూ", "मेन्यू")),
        ("activity", ("activity", "activity history", "activity log")),
    )
    nav_trigger = any(word in text for word in ("open", "show", "go to", "go", "కెళ్లు", "తెరువు", "खोल", "दिख"))
    if nav_trigger:
        matches = [(page, phrases) for page, phrases in navigation_patterns if any(phrase in text for phrase in phrases)]
        if len(matches) == 1:
            destination = matches[0][0]
    if destination:
        intent = "NAVIGATE"
    elif "cancel" in text or "कैंसल" in text or "radd" in text or "ರद्द" in text or "క్యాన్సిల్" in text or "రద్దు" in text or "cancel cheyyi" in text:
        whole_markers = ("entire", "whole", "all items", "మొత్తం", "पूरा", "सभी", "total")
        intent = "CANCEL_ORDER" if any(marker in text for marker in whole_markers) else "CANCEL_ITEM"
    elif "collected" in text or "picked up" in text or "ले गया" in text or "తీసుకెళ్ల" in text:
        intent = "MARK_COLLECTED"
    elif "ready" in text or "bump" in text or "रेडी" in text or "रिडी" in text or "రెడీ" in text:
        intent = "MARK_READY"
    elif "prepar" in text:
        intent = "MARK_PREPARING"
    elif "delayed" in text or "delay" in text:
        intent = "SHOW_DELAYED"
    elif "station" in text and ("show" in text or "pending" in text):
        intent = "SHOW_STATION_ORDERS"
    elif "priority" in text or "urgent" in text or "rush" in text:
        intent = "SET_PRIORITY"
    elif "add" in text or "जोड़" in text or "యాడ్" in text:
        intent = "ADD_ITEM"
    elif "show" in text or "list" in text or "दिख" in text or "చూప" in text:
        intent = "SHOW_ORDERS"
    else:
        intent = "UNKNOWN"
    return ParsedCommand(
        command_id=command_id or str(uuid.uuid4()),
        intent=intent,
        order_id=oid,
        quantity=qty,
        priority=priority,
        station=station,
        language=language,
        confidence=0.88 if intent != "UNKNOWN" else 0.2,
        destination=destination,
    )


def find_item(db: Session, requested: str | None, restaurant_id: int | None = None) -> MenuItem | None:
    if not requested:
        return None
    wanted = normalize(requested)
    statement = select(MenuItem)
    if restaurant_id is not None:
        statement = statement.where(MenuItem.restaurant_id == restaurant_id)
    items = db.scalars(statement).all()
    return next((item for item in items if wanted == normalize(item.name) or wanted in [normalize(a) for a in item.aliases.split(",")]), None)


def find_mentioned_items(db: Session, transcript: str, restaurant_id: int | None = None) -> list[MenuItem]:
    text = f" {normalize(transcript)} "
    matches = {}
    statement = select(MenuItem)
    if restaurant_id is not None:
        statement = statement.where(MenuItem.restaurant_id == restaurant_id)
    for item in db.scalars(statement).all():
        aliases = [item.name, *item.aliases.split(",")]
        found = False
        for alias in aliases:
            normalized = normalize(alias)
            if not normalized:
                continue
            variants = {normalized}
            if normalized.isascii():
                prefix, last_word = normalized.rsplit(" ", 1) if " " in normalized else ("", normalized)
                plural = f"{prefix} {last_word}s".strip()
                variants.add(plural)
                if last_word.endswith("y") and len(last_word) > 1:
                    variants.add(f"{prefix} {last_word[:-1]}ies".strip())
            if any(f" {variant} " in text for variant in variants):
                found = True
                break
        if found:
            matches[item.id] = item
    return list(matches.values())


def enrich_item(db: Session, parsed: ParsedCommand, transcript: str, restaurant_id: int | None = None) -> ParsedCommand:
    if parsed.item_name:
        return parsed
    matches = find_mentioned_items(db, transcript, restaurant_id)
    if len(matches) == 1:
        parsed.item_name = matches[0].name
    return parsed


def order_status(order: Order) -> str:
    statuses = [item.status for item in order.items]
    active = [s for s in statuses if s != "CANCELLED"]
    if not active:
        return "CANCELLED"
    if all(s == "COMPLETED" for s in active):
        return "COMPLETED"
    if all(s in {"READY", "COMPLETED"} for s in active):
        return "READY"
    if any(s == "PREPARING" for s in active):
        return "PREPARING"
    return "PENDING"


def serialize_order(order: Order) -> dict:
    total = sum(item.menu_item.price * item.quantity for item in order.items if item.status != "CANCELLED")
    return {"id": order.order_number, "customer_ref": order.customer_ref, "priority": order.priority, "created_at": order.created_at.isoformat(), "status": order_status(order), "total": round(total, 2), "items": [{"id": i.id, "name": i.menu_item.name, "quantity": i.quantity, "status": i.status, "station": i.menu_item.station, "prep_minutes": i.menu_item.prep_minutes} for i in order.items]}


def is_delayed(item: OrderItem) -> bool:
    if item.status in {"READY", "CANCELLED"}:
        return False
    elapsed = (datetime.now(timezone.utc).replace(tzinfo=None) - item.created_at).total_seconds() / 60
    return elapsed > 15


def log(db: Session, parsed: ParsedCommand, result: str, transcript: str, item_name: str | None = None, voice_based: bool = False, restaurant_id: int | None = None) -> None:
    db.add(ActivityLog(restaurant_id=restaurant_id or 1, command_id=parsed.command_id, action=parsed.intent, transcript=transcript, order_id=parsed.order_id, item_name=item_name, result=result, voice_based=voice_based))
