"""Directed graph and exchange cycle detection endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CycleListResponse, GraphResponse
from app.services import exchange_service

router = APIRouter(prefix="/api", tags=["Graph & Matching"])


@router.get("/graph", response_model=GraphResponse)
def get_exchange_graph(
    max_cycle_length: int = Query(default=3, ge=2, le=5),
    db: Session = Depends(get_db),
) -> GraphResponse:
    """Return all available item nodes, open offer edges, and detected exchange cycles."""
    return exchange_service.get_graph_snapshot(db=db, max_cycle_length=max_cycle_length)


@router.get("/cycles", response_model=CycleListResponse)
def find_exchange_cycles(
    max_cycle_length: int = Query(default=3, ge=2, le=5),
    min_cycle_length: int = Query(default=2, ge=2, le=5),
    user_id: int | None = Query(default=None, gt=0),
    item_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
) -> CycleListResponse:
    """Detect all unique simple directed cycles representing valid multi-person exchanges."""
    return exchange_service.detect_cycles(
        db=db,
        max_cycle_length=max_cycle_length,
        min_cycle_length=min_cycle_length,
        user_id=user_id,
        item_id=item_id,
    )
