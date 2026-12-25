"""Trade offer endpoints (create, list, cancel)."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth import get_current_user
from app.database import get_db
from app.models import Item, OfferStatus, TradeOffer, User
from app.schemas import OfferCreate, OfferRead
from app.services import exchange_service

router = APIRouter(prefix="/api/offers", tags=["Trade Offers"])


def _load_offer(db: Session, offer_id: int) -> TradeOffer | None:
    stmt = (
        select(TradeOffer)
        .options(
            joinedload(TradeOffer.user),
            joinedload(TradeOffer.offered_item),
            joinedload(TradeOffer.requested_item).joinedload(Item.owner),
        )
        .where(TradeOffer.id == offer_id)
    )
    return db.scalar(stmt)


def _serialize_offer(offer: TradeOffer) -> OfferRead:
    return OfferRead(
        id=offer.id,
        user_id=offer.user_id,
        username=offer.user.username if offer.user else None,
        offered_item_id=offer.offered_item_id,
        offered_item_title=offer.offered_item.title if offer.offered_item else None,
        requested_item_id=offer.requested_item_id,
        requested_item_title=offer.requested_item.title if offer.requested_item else None,
        requested_item_owner_id=offer.requested_item.owner_id if offer.requested_item else None,
        requested_item_owner_username=(
            offer.requested_item.owner.username
            if offer.requested_item and offer.requested_item.owner
            else None
        ),
        note=offer.note,
        status=offer.status,
        version=offer.version,
        created_at=offer.created_at,
        updated_at=offer.updated_at,
    )


@router.post("", response_model=OfferRead, status_code=status.HTTP_201_CREATED)
def create_offer(
    payload: OfferCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OfferRead:
    offer = exchange_service.create_offer(
        db=db,
        user_id=current_user.id,
        offered_item_id=payload.offered_item_id,
        requested_item_id=payload.requested_item_id,
        note=payload.note.strip(),
    )
    loaded = _load_offer(db, offer.id)
    assert loaded is not None
    return _serialize_offer(loaded)


@router.get("", response_model=list[OfferRead])
def list_offers(
    status_filter: OfferStatus | None = Query(default=None, alias="status"),
    user_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
) -> list[OfferRead]:
    stmt = (
        select(TradeOffer)
        .options(
            joinedload(TradeOffer.user),
            joinedload(TradeOffer.offered_item),
            joinedload(TradeOffer.requested_item).joinedload(Item.owner),
        )
        .order_by(TradeOffer.id)
    )
    if status_filter is not None:
        stmt = stmt.where(TradeOffer.status == status_filter)
    if user_id is not None:
        stmt = stmt.where(TradeOffer.user_id == user_id)
    return [_serialize_offer(offer) for offer in db.scalars(stmt).all()]


@router.get("/{offer_id}", response_model=OfferRead)
def get_offer(offer_id: int, db: Session = Depends(get_db)) -> OfferRead:
    offer = _load_offer(db, offer_id)
    if offer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Offer {offer_id} not found.")
    return _serialize_offer(offer)


@router.post("/{offer_id}/cancel", response_model=OfferRead)
def cancel_offer(
    offer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OfferRead:
    exchange_service.cancel_offer(db=db, offer_id=offer_id, actor_user_id=current_user.id)
    loaded = _load_offer(db, offer_id)
    assert loaded is not None
    return _serialize_offer(loaded)
