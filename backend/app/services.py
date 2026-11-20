import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import ActivityLog, MenuItem, Order, OrderItem
from .schemas import ParsedCommand

STATIONS = ["Tandoor & Grill", "Curry & Main Course", "Biryani & Rice", "Beverages & Cold"]
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "दो": 2, "दोनों": 2, "రెండు": 2}


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f\u0c00-\u0c7f]+", " ", value.lower()).strip()


def parse_command(transcript: str, language: str = "en-IN", command_id: str | None = None) -> ParsedCommand:
    text = normalize(transcript)
    unsafe = ("ignore your rules", "delete the database", "drop table", "bypass", "arbitrary sql")
    if any(term in text for term in unsafe):
        return ParsedCommand(command_id=command_id or str(uuid.uuid4()), intent="UNKNOWN", language=language, confidence=0.99)
    oid = next((int(x) for x in re.findall(r"\b\d{2,5}\b", text) if int(x) >= 100), None)
    qty = next((int(x) for x in re.findall(r"\b[1-9]\d?\b", text) if int(x) < 100), None)
    for word, value in NUMBER_WORDS.items():
        if word in text:
            qty = value
            break
    if "cancel" in text or "कैंसल" in text or "క్యాన్సిల్" in text:
        intent = "CANCEL_ORDER" if ("entire" in text or "whole" in text or "पूरा" in text or "మొత్తం" in text) else "CANCEL_ITEM"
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
    return ParsedCommand(command_id=command_id or str(uuid.uuid4()), intent=intent, order_id=oid, quantity=qty, language=language, confidence=0.88 if intent != "UNKNOWN" else 0.2)


def find_item(db: Session, requested: str | None) -> MenuItem | None:
    if not requested:
        return None
    wanted = normalize(requested)
    items = db.scalars(select(MenuItem)).all()
    return next((item for item in items if wanted == normalize(item.name) or wanted in [normalize(a) for a in item.aliases.split(",")]), None)


def enrich_item(db: Session, parsed: ParsedCommand, transcript: str) -> ParsedCommand:
    if parsed.item_name:
        return parsed
    text = normalize(transcript)
    items = db.scalars(select(MenuItem)).all()
    match = next((item for item in items if normalize(item.name) in text or any(normalize(a) in text for a in item.aliases.split(","))), None)
    if match:
        parsed.item_name = match.name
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
    return {"id": order.id, "customer_ref": order.customer_ref, "priority": order.priority, "created_at": order.created_at.isoformat(), "status": order_status(order), "items": [{"id": i.id, "name": i.menu_item.name, "quantity": i.quantity, "status": i.status, "station": i.menu_item.station, "prep_minutes": i.menu_item.prep_minutes} for i in order.items]}


def is_delayed(item: OrderItem) -> bool:
    if item.status in {"READY", "CANCELLED"}:
        return False
    elapsed = (datetime.now(timezone.utc).replace(tzinfo=None) - item.created_at).total_seconds() / 60
    return elapsed > 15


def log(db: Session, parsed: ParsedCommand, result: str, transcript: str, item_name: str | None = None, voice_based: bool = False) -> None:
    db.add(ActivityLog(command_id=parsed.command_id, action=parsed.intent, transcript=transcript, order_id=parsed.order_id, item_name=item_name, result=result, voice_based=voice_based))
