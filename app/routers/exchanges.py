"""Exchange proposal, confirmation, cancellation, expiry, and history endpoints."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import ExchangeStatus, User
from app.schemas import (
    ExchangeCancelRequest,
    ExchangeCreate,
    ExchangeRead,
    ExpireExchangesResponse,
)
from app.services import exchange_service

router = APIRouter(prefix="/api/exchanges", tags=["Exchanges"])


@router.post("", response_model=ExchangeRead, status_code=status.HTTP_201_CREATED)
def propose_exchange(
    payload: ExchangeCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExchangeRead:
    exchange = exchange_service.create_exchange(
        db=db,
        offer_ids=payload.offer_ids,
        initiated_by_user_id=current_user.id,
        auto_confirm_initiator=payload.auto_confirm_initiator,
        ttl_minutes=payload.ttl_minutes,
    )
    return exchange_service.serialize_exchange(exchange)


@router.post("/expire", response_model=ExpireExchangesResponse)
def expire_pending_exchanges(db: Session = Depends(get_db)) -> ExpireExchangesResponse:
    return ExpireExchangesResponse(**exchange_service.expire_stale_exchanges(db=db))


@router.get("", response_model=list[ExchangeRead])
def list_exchanges(
    status_filter: ExchangeStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[ExchangeRead]:
    exchanges = exchange_service.list_exchanges(db=db, status=status_filter)
    return [exchange_service.serialize_exchange(ex) for ex in exchanges]


@router.get("/{exchange_id}", response_model=ExchangeRead)
def get_exchange(exchange_id: int, db: Session = Depends(get_db)) -> ExchangeRead:
    exchange = exchange_service.get_exchange_by_id(db=db, exchange_id=exchange_id)
    return exchange_service.serialize_exchange(exchange)


@router.post("/{exchange_id}/confirm", response_model=ExchangeRead)
def confirm_exchange(
    exchange_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExchangeRead:
    exchange = exchange_service.confirm_exchange(
        db=db,
        exchange_id=exchange_id,
        actor_user_id=current_user.id,
    )
    return exchange_service.serialize_exchange(exchange)


@router.post("/{exchange_id}/cancel", response_model=ExchangeRead)
def cancel_exchange(
    exchange_id: int,
    payload: ExchangeCancelRequest = ExchangeCancelRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExchangeRead:
    exchange = exchange_service.cancel_exchange(
        db=db,
        exchange_id=exchange_id,
        actor_user_id=current_user.id,
        reason=payload.reason,
        withdraw_offer=payload.withdraw_offer,
    )
    return exchange_service.serialize_exchange(exchange)
