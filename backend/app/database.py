from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import re
import hashlib
import hmac
import secrets
from typing import Optional
from typing import Generator

os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT_RUNTIME", "1")
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, create_engine, func, select
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE_URL = "sqlite:///" + str(ROOT / "backend" / "loud_kitchen.db")
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL).strip()

if DATABASE_URL.startswith("sqlite"):
    if DATABASE_URL.startswith("sqlite:///"):
        database_path = DATABASE_URL.replace("sqlite:///", "", 1)
        if database_path and database_path != ":memory:":
            Path(database_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


Base = declarative_base()


class MenuItem(Base):
    __tablename__ = "menu_items"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    category = Column(String(40), nullable=False)
    price = Column(Float, nullable=False)
    station = Column(String(40), nullable=False)
    prep_minutes = Column(Integer, default=15)
    aliases = Column(String(500), default="")
    available = Column(Boolean, default=True)


class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    customer_ref = Column(String(100), nullable=False)
    priority = Column(String(20), default="NORMAL")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __tablename__ = "order_items"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"))
    menu_item_id = Column(Integer, ForeignKey("menu_items.id"))
    quantity = Column(Integer, nullable=False)
    status = Column(String(20), default="PENDING")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    order = relationship("Order", back_populates="items")
    menu_item = relationship("MenuItem")


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id = Column(Integer, primary_key=True)
    command_id = Column(String(80), index=True)
    action = Column(String(80))
    transcript = Column(String(500), default="")
    order_id = Column(Integer, nullable=True)
    item_name = Column(String(100), nullable=True)
    result = Column(String(500))
    voice_based = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(180), unique=True, nullable=False)
    name = Column(String(120), nullable=False)
    role = Column(String(30), nullable=False, default="STATION_COOK")
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


def password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
        return hmac.compare_digest(actual, digest)
    except Exception:
        return False


MENU = [
    ("Chicken Biryani", "BIRYANI", 220, "Biryani & Rice", 22, "chicken biryani,chicken biriyani,చికెన్ బిర్యానీ,चिकन बिरयानी"),
    ("Mutton Biryani", "BIRYANI", 280, "Biryani & Rice", 28, "mutton biryani,mutton biriyani"),
    ("Veg Biryani", "BIRYANI", 170, "Biryani & Rice", 18, "veg biryani,vegetable biryani,వెజ్ బిర్యానీ"),
    ("Egg Biryani", "BIRYANI", 190, "Biryani & Rice", 20, "egg biryani,అ egg బిర్యానీ"),
    ("Paneer Biryani", "BIRYANI", 210, "Biryani & Rice", 22, "paneer biryani"),
    ("Chicken 65", "STARTERS", 190, "Tandoor & Grill", 15, "chicken sixty five,chicken 65,चिकन 65"),
    ("Paneer Tikka", "STARTERS", 180, "Tandoor & Grill", 14, "paneer tikka,paneer tikka"),
    ("Gobi Manchurian", "STARTERS", 150, "Tandoor & Grill", 14, "gobi manchurian"),
    ("Veg Spring Rolls", "STARTERS", 140, "Tandoor & Grill", 12, "spring rolls"),
    ("Chilli Chicken", "STARTERS", 210, "Tandoor & Grill", 16, "chilli chicken"),
    ("Paneer Butter Masala", "CURRIES", 220, "Curry & Main Course", 18, "paneer butter masala,paneer butter,पनीर बटर मसाला,పన్నీర్ బటర్ మసాలా"),
    ("Butter Chicken", "CURRIES", 260, "Curry & Main Course", 22, "butter chicken"),
    ("Dal Tadka", "CURRIES", 140, "Curry & Main Course", 12, "dal tadka"),
    ("Kadai Paneer", "CURRIES", 210, "Curry & Main Course", 18, "kadai paneer"),
    ("Chicken Curry", "CURRIES", 230, "Curry & Main Course", 20, "chicken curry"),
    ("Masala Chai", "BEVERAGES", 60, "Beverages & Cold", 7, "masala chai,चाय,మసాలా చాయ్"),
    ("Cold Coffee", "BEVERAGES", 120, "Beverages & Cold", 8, "cold coffee"),
    ("Fresh Lime Soda", "BEVERAGES", 90, "Beverages & Cold", 6, "lime soda"),
    ("Mango Lassi", "BEVERAGES", 110, "Beverages & Cold", 7, "mango lassi,मैंगो लस्सी"),
    ("Buttermilk", "BEVERAGES", 60, "Beverages & Cold", 5, "buttermilk,chaas"),
    ("Tandoori Roti", "CURRIES", 35, "Tandoor & Grill", 6, "roti,tandoori roti"),
    ("Garlic Naan", "CURRIES", 70, "Tandoor & Grill", 7, "garlic naan"),
    ("Idli Sambar", "STARTERS", 100, "Tandoor & Grill", 10, "idli,idli sambar"),
    ("Masala Dosa", "STARTERS", 130, "Tandoor & Grill", 14, "masala dosa,मसाला डोसा,మసాలా దోస"),
    ("Gulab Jamun", "CURRIES", 90, "Curry & Main Course", 5, "gulab jamun"),
]


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(func.count(MenuItem.id))) == 0:
            db.add_all([MenuItem(name=n, category=c, price=p, station=s, prep_minutes=m, aliases=a) for n, c, p, s, m, a in MENU])
            db.commit()
        station_map = {
            "Biryani Station": "Biryani & Rice",
            "Starters Station": "Tandoor & Grill",
            "Curries Station": "Curry & Main Course",
            "Beverages Station": "Beverages & Cold",
        }
        for item in db.scalars(select(MenuItem)).all():
            if item.station in station_map:
                item.station = station_map[item.station]
            if item.name in {"Tandoori Roti", "Garlic Naan", "Idli Sambar", "Masala Dosa"}:
                item.station = "Tandoor & Grill"
            elif item.category == "CURRIES" and item.name not in {"Tandoori Roti", "Garlic Naan"}:
                item.station = "Curry & Main Course"
            elif item.category == "BEVERAGES":
                item.station = "Beverages & Cold"
            elif item.category == "BIRYANI":
                item.station = "Biryani & Rice"
        db.commit()
        if db.scalar(select(func.count(Order.id))) == 0:
            menu = {item.name: item for item in db.scalars(select(MenuItem)).all()}
            samples = [
                (101, "Table 4", [("Chicken Biryani", 2), ("Mango Lassi", 1)], "URGENT"),
                (102, "Online #A18", [("Masala Dosa", 2), ("Masala Chai", 2)], "NORMAL"),
                (103, "Table 2", [("Paneer Butter Masala", 1), ("Garlic Naan", 3)], "NORMAL"),
                (104, "Delivery #D44", [("Chicken Biryani", 1), ("Chicken 65", 1)], "URGENT"),
                (105, "Table 7", [("Masala Dosa", 1), ("Cold Coffee", 2)], "NORMAL"),
                (106, "Online #A19", [("Mutton Biryani", 1), ("Fresh Lime Soda", 1)], "NORMAL"),
                (107, "Table 1", [("Butter Chicken", 1), ("Tandoori Roti", 4)], "NORMAL"),
                (108, "Delivery #D45", [("Paneer Butter Masala", 1), ("Veg Spring Rolls", 1)], "URGENT"),
                (109, "Table 9", [("Veg Biryani", 2), ("Buttermilk", 2)], "NORMAL"),
                (110, "Online #A20", [("Chilli Chicken", 1), ("Gulab Jamun", 2)], "NORMAL"),
            ]
            for oid, customer, items, priority in samples:
                order = Order(id=oid, customer_ref=customer, priority=priority, created_at=datetime.now(timezone.utc) - timedelta(minutes=(oid % 7) * 9))
                order.items = [OrderItem(menu_item=menu[name], quantity=qty) for name, qty in items]
                db.add(order)
            db.commit()
