"""Pydantic request and response models."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ExchangeStatus, ItemCondition, ItemStatus, OfferStatus


# Auth & Users
class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(..., min_length=5, max_length=120)
    display_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=128)


class UserCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(..., min_length=5, max_length=120)
    display_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=6, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    display_name: str
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


# Items
class ItemCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="General", min_length=1, max_length=60)
    condition: ItemCondition = ItemCondition.GOOD
    estimated_value: Decimal = Field(default=Decimal("0.00"), ge=0)


class ItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    owner_username: str | None = None
    title: str
    description: str
    category: str
    condition: ItemCondition
    estimated_value: float
    status: ItemStatus
    version: int
    created_at: datetime
    updated_at: datetime


# Offers
class OfferCreate(BaseModel):
    offered_item_id: int = Field(..., gt=0)
    requested_item_id: int = Field(..., gt=0)
    note: str = Field(default="", max_length=255)


class OfferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    username: str | None = None
    offered_item_id: int
    offered_item_title: str | None = None
    requested_item_id: int
    requested_item_title: str | None = None
    requested_item_owner_id: int | None = None
    requested_item_owner_username: str | None = None
    note: str
    status: OfferStatus
    version: int
    created_at: datetime
    updated_at: datetime


# Graph & cycles
class GraphNode(BaseModel):
    item_id: int
    item_title: str
    owner_id: int
    owner_username: str
    owner_display_name: str
    category: str
    estimated_value: float
    status: ItemStatus


class GraphEdge(BaseModel):
    offer_id: int
    from_item_id: int
    to_item_id: int
    from_user_id: int
    to_user_id: int
    from_username: str
    to_username: str
    note: str


class CycleStep(BaseModel):
    step_order: int
    offer_id: int
    from_user_id: int
    from_username: str
    to_user_id: int
    to_username: str
    gives_item_id: int
    gives_item_title: str
    receives_item_id: int
    receives_item_title: str


class DetectedCycle(BaseModel):
    cycle_id: str
    cycle_length: int
    offer_ids: list[int]
    item_ids: list[int]
    user_ids: list[int]
    steps: list[CycleStep]
    summary: str


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    cycles: list[DetectedCycle]
    stats: dict[str, int]


class CycleListResponse(BaseModel):
    max_cycle_length: int
    total_cycles: int
    direct_swaps: int
    three_way_exchanges: int
    cycles: list[DetectedCycle]


# Exchanges
class ExchangeCreate(BaseModel):
    offer_ids: list[int] = Field(..., min_length=2, max_length=5)
    auto_confirm_initiator: bool = True
    ttl_minutes: int | None = Field(default=None, ge=1, le=10080)


class ExchangeCancelRequest(BaseModel):
    reason: str = Field(default="Cancelled by participant", max_length=255)
    withdraw_offer: bool = False


class ExchangeParticipantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    offer_id: int
    from_user_id: int
    from_username: str | None = None
    to_user_id: int
    to_username: str | None = None
    item_id: int
    item_title: str | None = None
    step_order: int
    confirmed: bool
    confirmed_at: datetime | None = None


class ExchangeEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exchange_id: int | None = None
    offer_id: int | None = None
    actor_user_id: int | None = None
    event_type: str
    detail: str
    created_at: datetime


class ExchangeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cycle_length: int
    status: ExchangeStatus
    version: int
    initiated_by_user_id: int
    cancelled_by_user_id: int | None = None
    cancel_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    expires_at: datetime | None = None
    participants: list[ExchangeParticipantRead] = Field(default_factory=list)
    events: list[ExchangeEventRead] = Field(default_factory=list)


class ExpireExchangesResponse(BaseModel):
    expired_count: int
    expired_exchange_ids: list[int]
    released_item_ids: list[int]
