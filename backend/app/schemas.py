from typing import Literal
from pydantic import BaseModel, Field

Intent = Literal["ADD_ITEM", "CANCEL_ITEM", "CANCEL_ORDER", "UPDATE_QUANTITY", "MARK_PREPARING", "MARK_READY", "MARK_COLLECTED", "SET_PRIORITY", "SHOW_ORDERS", "SHOW_DELAYED", "SHOW_STATION_ORDERS", "NAVIGATE", "UNKNOWN"]


class CommandRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=500)
    language: str = "en-IN"
    confirmed: bool = False
    command_id: str | None = None
    voice_based: bool = False


class ParsedCommand(BaseModel):
    command_id: str
    intent: Intent
    order_id: int | None = None
    item_name: str | None = None
    quantity: int | None = None
    priority: str | None = None
    station: str | None = None
    language: str = "en-IN"
    confidence: float = 0.0
    destination: str | None = None


class OrderCreate(BaseModel):
    customer_ref: str = "Walk-in"
    priority: Literal["NORMAL", "URGENT"] = "NORMAL"
    items: list[dict] = Field(min_length=1)


class StatusUpdate(BaseModel):
    status: Literal["PENDING", "PREPARING", "READY", "COMPLETED"]


class PriorityUpdate(BaseModel):
    priority: Literal["NORMAL", "URGENT"]


class MenuAvailabilityUpdate(BaseModel):
    available: bool


class MenuItemCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    category: str = Field(min_length=2, max_length=40)
    price: float = Field(gt=0)
    station: str = Field(min_length=2, max_length=40)
    prep_minutes: int = Field(default=15, ge=1, le=180)
    aliases: str = ""


class MenuItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    category: str | None = Field(default=None, min_length=2, max_length=40)
    price: float | None = Field(default=None, gt=0)
    station: str | None = Field(default=None, min_length=2, max_length=40)
    prep_minutes: int | None = Field(default=None, ge=1, le=180)
    aliases: str | None = None


class DemoOrderRequest(BaseModel):
    source: Literal["ZOMATO", "SWIGGY", "DINE-IN"] = "DINE-IN"


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=128)
    restaurant_name: str = Field(default="My Restaurant", min_length=2, max_length=120)
    restaurant_slug: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=1, max_length=128)
    restaurant_slug: str | None = Field(default=None, max_length=120)


class CancellationRequest(BaseModel):
    reason: str = Field(default="Staff cancellation", min_length=2, max_length=300)
