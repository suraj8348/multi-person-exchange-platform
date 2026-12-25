"""Item inventory endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth import get_current_user
from app.database import get_db
from app.models import Item, ItemStatus, User
from app.schemas import ItemCreate, ItemRead

router = APIRouter(prefix="/api/items", tags=["Items"])


def _serialize_item(item: Item) -> ItemRead:
    return ItemRead(
        id=item.id,
        owner_id=item.owner_id,
        owner_username=item.owner.username if item.owner else None,
        title=item.title,
        description=item.description,
        category=item.category,
        condition=item.condition,
        estimated_value=float(item.estimated_value),
        status=item.status,
        version=item.version,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.post("", response_model=ItemRead, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ItemCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ItemRead:
    item = Item(
        owner_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        category=payload.category.strip(),
        condition=payload.condition,
        estimated_value=payload.estimated_value,
        status=ItemStatus.AVAILABLE,
        version=1,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    item.owner = current_user
    return _serialize_item(item)


@router.get("", response_model=list[ItemRead])
def list_items(
    status_filter: ItemStatus | None = Query(default=None, alias="status"),
    owner_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
) -> list[ItemRead]:
    stmt = select(Item).options(joinedload(Item.owner)).order_by(Item.id)
    if status_filter is not None:
        stmt = stmt.where(Item.status == status_filter)
    if owner_id is not None:
        stmt = stmt.where(Item.owner_id == owner_id)
    return [_serialize_item(item) for item in db.scalars(stmt).all()]


@router.get("/{item_id}", response_model=ItemRead)
def get_item(item_id: int, db: Session = Depends(get_db)) -> ItemRead:
    stmt = select(Item).options(joinedload(Item.owner)).where(Item.id == item_id)
    item = db.scalar(stmt)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Item {item_id} not found.")
    return _serialize_item(item)
