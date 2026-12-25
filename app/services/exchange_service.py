"""Exchange matching, locking, confirmation, and cancellation logic.

To avoid race conditions and deadlocks:
- Lock offers and items in sorted id order (with SELECT ... FOR UPDATE on MySQL).
- Update rows with a WHERE status/version check and make sure rowcount == 1.
- On SQLite, start with BEGIN IMMEDIATE so concurrent threads wait cleanly.
"""

from collections import defaultdict
from datetime import timedelta
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.graph import ExchangeCycle, ExchangeGraph, OfferEdge, format_cycle_summary, validate_cycle_edges
from app.models import (
    Exchange,
    ExchangeEvent,
    ExchangeParticipant,
    ExchangeStatus,
    Item,
    ItemStatus,
    OfferStatus,
    TradeOffer,
    User,
    utcnow,
)
from app.schemas import (
    CycleListResponse,
    CycleStep,
    DetectedCycle,
    ExchangeEventRead,
    ExchangeParticipantRead,
    ExchangeRead,
    GraphEdge,
    GraphNode,
    GraphResponse,
)


class ServiceError(Exception):
    status_code: int = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ServiceError):
    status_code = 404


class ForbiddenError(ServiceError):
    status_code = 403


class ConflictError(ServiceError):
    status_code = 409


class ValidationDomainError(ServiceError):
    status_code = 400


def _begin_write_transaction(db: Session) -> None:
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "sqlite":
        if db.in_transaction():
            db.rollback()
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def _supports_for_update(db: Session) -> bool:
    dialect = db.bind.dialect.name if db.bind is not None else ""
    return dialect in {"mysql", "postgresql", "mariadb"}


def _log_event(
    db: Session,
    event_type: str,
    detail: str,
    exchange_id: int | None = None,
    offer_id: int | None = None,
    actor_user_id: int | None = None,
) -> None:
    db.add(
        ExchangeEvent(
            exchange_id=exchange_id,
            offer_id=offer_id,
            actor_user_id=actor_user_id,
            event_type=event_type,
            detail=detail[:500],
        )
    )


def _load_open_offer_edges(db: Session) -> tuple[list[OfferEdge], dict[int, Item], dict[int, User]]:
    """Fetch all AVAILABLE items and OPEN offers between available items."""
    stmt = (
        select(TradeOffer)
        .options(
            joinedload(TradeOffer.user),
            joinedload(TradeOffer.offered_item).joinedload(Item.owner),
            joinedload(TradeOffer.requested_item).joinedload(Item.owner),
        )
        .where(TradeOffer.status == OfferStatus.OPEN)
        .order_by(TradeOffer.id)
    )
    offers = list(db.scalars(stmt).all())

    items_map: dict[int, Item] = {}
    users_map: dict[int, User] = {}
    edges: list[OfferEdge] = []

    for offer in offers:
        offered = offer.offered_item
        requested = offer.requested_item
        if offered.status != ItemStatus.AVAILABLE or requested.status != ItemStatus.AVAILABLE:
            continue
        if offered.owner_id != offer.user_id or offered.owner_id == requested.owner_id:
            continue

        items_map[offered.id] = offered
        items_map[requested.id] = requested
        users_map[offered.owner_id] = offered.owner
        users_map[requested.owner_id] = requested.owner

        edges.append(
            OfferEdge(
                offer_id=offer.id,
                from_item_id=offered.id,
                to_item_id=requested.id,
                from_user_id=offered.owner_id,
                to_user_id=requested.owner_id,
                from_item_title=offered.title,
                to_item_title=requested.title,
                from_username=offered.owner.username,
                to_username=requested.owner.username,
                note=offer.note,
            )
        )

    return edges, items_map, users_map


def _cycle_to_schema(cycle: ExchangeCycle) -> DetectedCycle:
    n = len(cycle.edges)
    steps = [
        CycleStep(
            step_order=idx,
            offer_id=edge.offer_id,
            from_user_id=edge.from_user_id,
            from_username=edge.from_username,
            # In the "offers -> wants" graph, the previous edge's owner is the person
            # who requested this item and should actually receive it.
            to_user_id=cycle.edges[(idx - 1) % n].from_user_id,
            to_username=cycle.edges[(idx - 1) % n].from_username,
            gives_item_id=edge.from_item_id,
            gives_item_title=edge.from_item_title,
            receives_item_id=edge.to_item_id,
            receives_item_title=edge.to_item_title,
        )
        for idx, edge in enumerate(cycle.edges)
    ]
    return DetectedCycle(
        cycle_id=cycle.cycle_id,
        cycle_length=cycle.cycle_length,
        offer_ids=cycle.offer_ids,
        item_ids=cycle.item_ids,
        user_ids=cycle.user_ids,
        steps=steps,
        summary=format_cycle_summary(cycle),
    )


def get_graph_snapshot(db: Session, max_cycle_length: int = 3) -> GraphResponse:
    """Return full directed graph snapshot including all AVAILABLE items and detected cycles."""
    settings = get_settings()
    bounded_max = max(2, min(max_cycle_length, settings.max_allowed_cycle_length))

    all_available_items = list(
        db.scalars(
            select(Item)
            .options(joinedload(Item.owner))
            .where(Item.status == ItemStatus.AVAILABLE)
            .order_by(Item.id)
        ).all()
    )
    edges, _, _ = _load_open_offer_edges(db)
    graph = ExchangeGraph(edges)
    detected = graph.find_cycles(max_cycle_length=bounded_max)
    cycle_schemas = [_cycle_to_schema(c) for c in detected]

    nodes = [
        GraphNode(
            item_id=item.id,
            item_title=item.title,
            owner_id=item.owner_id,
            owner_username=item.owner.username,
            owner_display_name=item.owner.display_name,
            category=item.category,
            estimated_value=float(item.estimated_value),
            status=item.status,
        )
        for item in all_available_items
    ]
    graph_edges = [
        GraphEdge(
            offer_id=e.offer_id,
            from_item_id=e.from_item_id,
            to_item_id=e.to_item_id,
            from_user_id=e.from_user_id,
            to_user_id=e.to_user_id,
            from_username=e.from_username,
            to_username=e.to_username,
            note=e.note,
        )
        for e in edges
    ]

    active_exchanges_count = len(
        db.scalars(select(Exchange.id).where(Exchange.status == ExchangeStatus.PENDING)).all()
    )
    completed_exchanges_count = len(
        db.scalars(select(Exchange.id).where(Exchange.status == ExchangeStatus.COMPLETED)).all()
    )

    return GraphResponse(
        nodes=nodes,
        edges=graph_edges,
        cycles=cycle_schemas,
        stats={
            "available_items": len(nodes),
            "open_offers": len(graph_edges),
            "detected_cycles": len(cycle_schemas),
            "direct_swaps": sum(1 for c in cycle_schemas if c.cycle_length == 2),
            "three_way_exchanges": sum(1 for c in cycle_schemas if c.cycle_length == 3),
            "pending_exchanges": active_exchanges_count,
            "completed_exchanges": completed_exchanges_count,
        },
    )


def detect_cycles(
    db: Session,
    max_cycle_length: int = 3,
    min_cycle_length: int = 2,
    user_id: int | None = None,
    item_id: int | None = None,
) -> CycleListResponse:
    """Detect unique valid exchange cycles with optional filtering by user or item."""
    settings = get_settings()
    bounded_max = max(2, min(max_cycle_length, settings.max_allowed_cycle_length))
    bounded_min = max(2, min(min_cycle_length, bounded_max))

    edges, _, _ = _load_open_offer_edges(db)
    graph = ExchangeGraph(edges)
    cycles = graph.find_cycles(
        max_cycle_length=bounded_max,
        min_cycle_length=bounded_min,
        include_user_id=user_id,
        include_item_id=item_id,
    )
    schemas = [_cycle_to_schema(c) for c in cycles]
    return CycleListResponse(
        max_cycle_length=bounded_max,
        total_cycles=len(schemas),
        direct_swaps=sum(1 for c in schemas if c.cycle_length == 2),
        three_way_exchanges=sum(1 for c in schemas if c.cycle_length == 3),
        cycles=schemas,
    )


def create_offer(
    db: Session,
    user_id: int,
    offered_item_id: int,
    requested_item_id: int,
    note: str = "",
) -> TradeOffer:
    """Create a validated OPEN trade offer atomically."""
    if offered_item_id == requested_item_id:
        raise ValidationDomainError("Cannot trade an item for itself.")

    try:
        _begin_write_transaction(db)
        user = db.get(User, user_id)
        if user is None:
            raise NotFoundError(f"User {user_id} not found.")

        sorted_ids = sorted([offered_item_id, requested_item_id])
        items_stmt = select(Item).where(Item.id.in_(sorted_ids)).order_by(Item.id)
        if _supports_for_update(db):
            items_stmt = items_stmt.with_for_update()
        items = {item.id: item for item in db.scalars(items_stmt).all()}

        offered = items.get(offered_item_id)
        requested = items.get(requested_item_id)
        if offered is None:
            raise NotFoundError(f"Offered item {offered_item_id} not found.")
        if requested is None:
            raise NotFoundError(f"Requested item {requested_item_id} not found.")

        if offered.owner_id != user_id:
            raise ForbiddenError("You can only offer an item that you own.")
        if requested.owner_id == user_id:
            raise ValidationDomainError("Requested item must belong to another user.")
        if offered.status != ItemStatus.AVAILABLE:
            raise ConflictError(f"Offered item '{offered.title}' is not available (status={offered.status.value}).")
        if requested.status != ItemStatus.AVAILABLE:
            raise ConflictError(
                f"Requested item '{requested.title}' is not available (status={requested.status.value})."
            )

        duplicate = db.scalar(
            select(TradeOffer.id).where(
                TradeOffer.offered_item_id == offered_item_id,
                TradeOffer.requested_item_id == requested_item_id,
                TradeOffer.status == OfferStatus.OPEN,
            )
        )
        if duplicate is not None:
            raise ConflictError(f"An identical open offer already exists (offer_id={duplicate}).")

        offer = TradeOffer(
            user_id=user_id,
            offered_item_id=offered_item_id,
            requested_item_id=requested_item_id,
            note=note,
            status=OfferStatus.OPEN,
            version=1,
        )
        db.add(offer)
        db.flush()
        _log_event(
            db,
            event_type="OFFER_CREATED",
            detail=f"Offer #{offer.id}: item #{offered_item_id} -> item #{requested_item_id}",
            offer_id=offer.id,
            actor_user_id=user_id,
        )
        db.commit()
        db.refresh(offer)
        return offer
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def cancel_offer(db: Session, offer_id: int, actor_user_id: int) -> TradeOffer:
    """Cancel an OPEN trade offer atomically."""
    try:
        _begin_write_transaction(db)
        stmt = select(TradeOffer).where(TradeOffer.id == offer_id)
        if _supports_for_update(db):
            stmt = stmt.with_for_update()
        offer = db.scalar(stmt)
        if offer is None:
            raise NotFoundError(f"Offer {offer_id} not found.")
        if offer.user_id != actor_user_id:
            raise ForbiddenError("Only the offer creator can cancel this offer.")
        if offer.status == OfferStatus.LOCKED:
            active_participant = db.scalar(
                select(ExchangeParticipant)
                .join(Exchange, ExchangeParticipant.exchange_id == Exchange.id)
                .where(
                    ExchangeParticipant.offer_id == offer_id,
                    Exchange.status == ExchangeStatus.PENDING,
                )
            )
            hint = f" (exchange_id={active_participant.exchange_id})" if active_participant else ""
            raise ConflictError(
                f"Offer {offer_id} is locked in a pending exchange{hint}. Cancel that exchange first."
            )
        if offer.status != OfferStatus.OPEN:
            raise ConflictError(f"Offer {offer_id} cannot be cancelled (status={offer.status.value}).")

        res = db.execute(
            update(TradeOffer)
            .where(
                TradeOffer.id == offer_id,
                TradeOffer.status == OfferStatus.OPEN,
                TradeOffer.version == offer.version,
            )
            .values(status=OfferStatus.CANCELLED, version=offer.version + 1, updated_at=utcnow())
        )
        if res.rowcount != 1:
            raise ConflictError(f"Concurrent update prevented cancelling offer {offer_id}. Please retry.")

        _log_event(
            db,
            event_type="OFFER_CANCELLED",
            detail=f"Offer #{offer_id} cancelled by user #{actor_user_id}",
            offer_id=offer_id,
            actor_user_id=actor_user_id,
        )
        db.commit()
        db.refresh(offer)
        return offer
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def create_exchange(
    db: Session,
    offer_ids: list[int],
    initiated_by_user_id: int,
    auto_confirm_initiator: bool = True,
    ttl_minutes: int | None = None,
) -> Exchange:
    """Lock a valid cycle as a PENDING exchange (raises 409 if another request wins)."""
    settings = get_settings()
    unique_offer_ids = sorted(set(offer_ids))
    if len(unique_offer_ids) != len(offer_ids):
        raise ValidationDomainError("offer_ids must not contain duplicates.")
    if len(unique_offer_ids) < 2:
        raise ValidationDomainError("At least 2 distinct offers are required to form an exchange.")
    if len(unique_offer_ids) > settings.max_allowed_cycle_length:
        raise ValidationDomainError(
            f"Cycle length cannot exceed {settings.max_allowed_cycle_length}."
        )

    try:
        _begin_write_transaction(db)

        initiator = db.get(User, initiated_by_user_id)
        if initiator is None:
            raise NotFoundError(f"Initiating user {initiated_by_user_id} not found.")

        # Lock offers in sorted id order to prevent deadlocks
        offer_stmt = (
            select(TradeOffer)
            .where(TradeOffer.id.in_(unique_offer_ids))
            .order_by(TradeOffer.id)
        )
        if _supports_for_update(db):
            offer_stmt = offer_stmt.with_for_update()
        locked_offers = list(db.scalars(offer_stmt).all())
        if len(locked_offers) != len(unique_offer_ids):
            found = {o.id for o in locked_offers}
            missing = [oid for oid in unique_offer_ids if oid not in found]
            raise NotFoundError(f"Offer(s) not found: {missing}")

        for offer in locked_offers:
            if offer.status != OfferStatus.OPEN:
                raise ConflictError(
                    f"Offer {offer.id} is no longer open (status={offer.status.value})."
                )

        # Lock items in sorted id order as well
        item_ids = sorted({i for o in locked_offers for i in (o.offered_item_id, o.requested_item_id)})
        item_stmt = select(Item).where(Item.id.in_(item_ids)).order_by(Item.id)
        if _supports_for_update(db):
            item_stmt = item_stmt.with_for_update()
        items_by_id = {item.id: item for item in db.scalars(item_stmt).all()}

        for item_id in item_ids:
            item = items_by_id.get(item_id)
            if item is None:
                raise NotFoundError(f"Item {item_id} not found.")
            if item.status != ItemStatus.AVAILABLE:
                raise ConflictError(
                    f"Item '{item.title}' (#{item.id}) is already {item.status.value} and cannot be locked."
                )

        # Double-check ownership and make sure these offers actually form one closed cycle
        edges: list[OfferEdge] = []
        offers_by_id: dict[int, TradeOffer] = {}
        for offer in locked_offers:
            offered = items_by_id[offer.offered_item_id]
            requested = items_by_id[offer.requested_item_id]
            if offered.owner_id != offer.user_id:
                raise ConflictError(f"Offer {offer.id} is stale: offered item changed owner.")
            offers_by_id[offer.id] = offer
            edges.append(
                OfferEdge(
                    offer_id=offer.id,
                    from_item_id=offered.id,
                    to_item_id=requested.id,
                    from_user_id=offered.owner_id,
                    to_user_id=requested.owner_id,
                    from_item_title=offered.title,
                    to_item_title=requested.title,
                )
            )

        try:
            ordered_edges = validate_cycle_edges(edges, max_cycle_length=settings.max_allowed_cycle_length)
        except ValueError as exc:
            raise ValidationDomainError(str(exc)) from exc

        participant_user_ids = {e.from_user_id for e in ordered_edges}
        if initiated_by_user_id not in participant_user_ids:
            raise ForbiddenError("Only a participant in the cycle can initiate this exchange.")

        # Reserve each item only if it is still AVAILABLE at the version we read
        now = utcnow()
        for item_id in item_ids:
            item = items_by_id[item_id]
            res = db.execute(
                update(Item)
                .where(
                    Item.id == item_id,
                    Item.status == ItemStatus.AVAILABLE,
                    Item.version == item.version,
                )
                .values(status=ItemStatus.RESERVED, version=item.version + 1, updated_at=now)
            )
            if res.rowcount != 1:
                raise ConflictError(
                    f"Concurrent request already reserved item '{item.title}' (#{item_id})."
                )

        # Lock each offer only if it is still OPEN at the version we read
        for offer in locked_offers:
            res = db.execute(
                update(TradeOffer)
                .where(
                    TradeOffer.id == offer.id,
                    TradeOffer.status == OfferStatus.OPEN,
                    TradeOffer.version == offer.version,
                )
                .values(status=OfferStatus.LOCKED, version=offer.version + 1, updated_at=now)
            )
            if res.rowcount != 1:
                raise ConflictError(f"Concurrent request already locked offer #{offer.id}.")

        # 6. Persist exchange header and ordered cycle participants.
        ttl = ttl_minutes if ttl_minutes is not None else settings.exchange_ttl_minutes
        exchange = Exchange(
            cycle_length=len(ordered_edges),
            status=ExchangeStatus.PENDING,
            version=1,
            initiated_by_user_id=initiated_by_user_id,
            expires_at=now + timedelta(minutes=ttl),
        )
        db.add(exchange)
        db.flush()

        n = len(ordered_edges)
        for step_order, edge in enumerate(ordered_edges):
            is_initiator = edge.from_user_id == initiated_by_user_id and auto_confirm_initiator
            # Previous participant in the cycle is the one who requested this item
            recipient_user_id = ordered_edges[(step_order - 1) % n].from_user_id
            db.add(
                ExchangeParticipant(
                    exchange_id=exchange.id,
                    offer_id=edge.offer_id,
                    from_user_id=edge.from_user_id,
                    to_user_id=recipient_user_id,
                    item_id=edge.from_item_id,
                    step_order=step_order,
                    confirmed=is_initiator,
                    confirmed_at=now if is_initiator else None,
                )
            )

        _log_event(
            db,
            event_type="EXCHANGE_PROPOSED",
            detail=(
                f"{len(ordered_edges)}-way exchange proposed with offers {unique_offer_ids} "
                f"and items {item_ids}."
            ),
            exchange_id=exchange.id,
            actor_user_id=initiated_by_user_id,
        )
        if auto_confirm_initiator:
            _log_event(
                db,
                event_type="PARTICIPANT_CONFIRMED",
                detail=f"Initiator user #{initiated_by_user_id} auto-confirmed exchange #{exchange.id}.",
                exchange_id=exchange.id,
                actor_user_id=initiated_by_user_id,
            )

        db.commit()
        return get_exchange_by_id(db, exchange.id)
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def confirm_exchange(db: Session, exchange_id: int, actor_user_id: int) -> Exchange:
    """Confirm participation; when all participants confirm, atomically swap all items."""
    try:
        _begin_write_transaction(db)

        ex_stmt = select(Exchange).where(Exchange.id == exchange_id)
        if _supports_for_update(db):
            ex_stmt = ex_stmt.with_for_update()
        exchange = db.scalar(ex_stmt)
        if exchange is None:
            raise NotFoundError(f"Exchange {exchange_id} not found.")
        if exchange.status != ExchangeStatus.PENDING:
            raise ConflictError(
                f"Exchange {exchange_id} cannot be confirmed (status={exchange.status.value})."
            )

        now = utcnow()
        if exchange.expires_at is not None and exchange.expires_at <= now:
            _release_exchange_locked(
                db=db,
                exchange=exchange,
                reason="Expired before all participants confirmed",
                now=now,
                event_type="EXCHANGE_EXPIRED",
                actor_user_id=None,
                withdraw_offer=False,
            )
            db.commit()
            raise ConflictError(
                f"Exchange {exchange_id} has expired and was cancelled. Locked items have been released."
            )

        part_stmt = (
            select(ExchangeParticipant)
            .where(ExchangeParticipant.exchange_id == exchange_id)
            .order_by(ExchangeParticipant.step_order)
        )
        if _supports_for_update(db):
            part_stmt = part_stmt.with_for_update()
        participants = list(db.scalars(part_stmt).all())

        target = next((p for p in participants if p.from_user_id == actor_user_id), None)
        if target is None:
            raise ForbiddenError(f"User {actor_user_id} is not a participant in exchange {exchange_id}.")
        if target.confirmed:
            raise ConflictError(f"User {actor_user_id} has already confirmed exchange {exchange_id}.")

        res = db.execute(
            update(ExchangeParticipant)
            .where(
                ExchangeParticipant.id == target.id,
                ExchangeParticipant.confirmed.is_(False),
            )
            .values(confirmed=True, confirmed_at=now)
        )
        if res.rowcount != 1:
            raise ConflictError("Concurrent confirmation detected for this participant.")

        target.confirmed = True
        target.confirmed_at = now
        _log_event(
            db,
            event_type="PARTICIPANT_CONFIRMED",
            detail=f"User #{actor_user_id} confirmed exchange #{exchange_id}.",
            exchange_id=exchange_id,
            actor_user_id=actor_user_id,
        )

        # Execute full cyclic ownership transfer once everyone has confirmed.
        if all(p.confirmed for p in participants):
            ex_res = db.execute(
                update(Exchange)
                .where(
                    Exchange.id == exchange_id,
                    Exchange.status == ExchangeStatus.PENDING,
                    Exchange.version == exchange.version,
                )
                .values(
                    status=ExchangeStatus.COMPLETED,
                    version=exchange.version + 1,
                    completed_at=now,
                    updated_at=now,
                )
            )
            if ex_res.rowcount != 1:
                raise ConflictError(
                    f"Exchange {exchange_id} changed state concurrently before completion."
                )

            item_ids = sorted(p.item_id for p in participants)
            item_stmt = select(Item).where(Item.id.in_(item_ids)).order_by(Item.id)
            if _supports_for_update(db):
                item_stmt = item_stmt.with_for_update()
            items_by_id = {item.id: item for item in db.scalars(item_stmt).all()}

            participant_by_item = {p.item_id: p for p in participants}
            for item_id in item_ids:
                item = items_by_id[item_id]
                p = participant_by_item[item_id]
                item_res = db.execute(
                    update(Item)
                    .where(
                        Item.id == item_id,
                        Item.status == ItemStatus.RESERVED,
                        Item.version == item.version,
                    )
                    .values(
                        owner_id=p.to_user_id,
                        status=ItemStatus.EXCHANGED,
                        version=item.version + 1,
                        updated_at=now,
                    )
                )
                if item_res.rowcount != 1:
                    raise ConflictError(f"Item #{item_id} was modified concurrently during swap.")

            offer_ids = sorted(p.offer_id for p in participants)
            offer_stmt = select(TradeOffer).where(TradeOffer.id.in_(offer_ids)).order_by(TradeOffer.id)
            if _supports_for_update(db):
                offer_stmt = offer_stmt.with_for_update()
            for offer in db.scalars(offer_stmt).all():
                offer_res = db.execute(
                    update(TradeOffer)
                    .where(
                        TradeOffer.id == offer.id,
                        TradeOffer.status == OfferStatus.LOCKED,
                        TradeOffer.version == offer.version,
                    )
                    .values(status=OfferStatus.COMPLETED, version=offer.version + 1, updated_at=now)
                )
                if offer_res.rowcount != 1:
                    raise ConflictError(f"Offer #{offer.id} was modified concurrently during completion.")

            # Auto-cancel competing OPEN offers that involve any of the now-exchanged items.
            competing_stmt = (
                select(TradeOffer)
                .where(
                    TradeOffer.status == OfferStatus.OPEN,
                    TradeOffer.id.not_in(offer_ids),
                    or_(
                        TradeOffer.offered_item_id.in_(item_ids),
                        TradeOffer.requested_item_id.in_(item_ids),
                    ),
                )
                .order_by(TradeOffer.id)
            )
            if _supports_for_update(db):
                competing_stmt = competing_stmt.with_for_update()
            competing_offers = list(db.scalars(competing_stmt).all())
            for stale_offer in competing_offers:
                stale_offer.status = OfferStatus.CANCELLED
                stale_offer.version += 1
                stale_offer.updated_at = now
                _log_event(
                    db,
                    event_type="AUTO_CANCELLED_CONFLICT",
                    detail=(
                        f"Competing offer #{stale_offer.id} auto-cancelled because one of its items "
                        f"was traded in exchange #{exchange_id}."
                    ),
                    exchange_id=exchange_id,
                    offer_id=stale_offer.id,
                )

            _log_event(
                db,
                event_type="EXCHANGE_COMPLETED",
                detail=(
                    f"{len(participants)}-way exchange completed; ownership rotated for items {item_ids}. "
                    f"Auto-cancelled {len(competing_offers)} competing offer(s)."
                ),
                exchange_id=exchange_id,
                actor_user_id=actor_user_id,
            )

        db.commit()
        return get_exchange_by_id(db, exchange_id)
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def cancel_exchange(
    db: Session,
    exchange_id: int,
    actor_user_id: int,
    reason: str = "Cancelled by participant",
    withdraw_offer: bool = False,
) -> Exchange:
    """Cancel a pending exchange and unlock everyone's items and offers."""
    try:
        _begin_write_transaction(db)

        ex_stmt = select(Exchange).where(Exchange.id == exchange_id)
        if _supports_for_update(db):
            ex_stmt = ex_stmt.with_for_update()
        exchange = db.scalar(ex_stmt)
        if exchange is None:
            raise NotFoundError(f"Exchange {exchange_id} not found.")
        if exchange.status != ExchangeStatus.PENDING:
            raise ConflictError(
                f"Exchange {exchange_id} cannot be cancelled (status={exchange.status.value})."
            )

        part_stmt = (
            select(ExchangeParticipant)
            .where(ExchangeParticipant.exchange_id == exchange_id)
            .order_by(ExchangeParticipant.step_order)
        )
        participants = list(db.scalars(part_stmt).all())
        actor_participant = next((p for p in participants if p.from_user_id == actor_user_id), None)
        if actor_participant is None:
            raise ForbiddenError(f"User {actor_user_id} is not a participant in exchange {exchange_id}.")

        now = utcnow()
        _release_exchange_locked(
            db=db,
            exchange=exchange,
            reason=reason,
            now=now,
            event_type="EXCHANGE_CANCELLED",
            actor_user_id=actor_user_id,
            withdraw_offer=withdraw_offer,
            actor_offer_id=actor_participant.offer_id,
        )
        db.commit()
        return get_exchange_by_id(db, exchange_id)
    except ServiceError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


def _release_exchange_locked(
    db: Session,
    exchange: Exchange,
    reason: str,
    now,
    event_type: str,
    actor_user_id: int | None,
    withdraw_offer: bool = False,
    actor_offer_id: int | None = None,
) -> list[int]:
    """Mark a locked PENDING exchange as CANCELLED and release its items and offers."""
    participants = list(
        db.scalars(
            select(ExchangeParticipant)
            .where(ExchangeParticipant.exchange_id == exchange.id)
            .order_by(ExchangeParticipant.step_order)
        ).all()
    )

    ex_res = db.execute(
        update(Exchange)
        .where(
            Exchange.id == exchange.id,
            Exchange.status == ExchangeStatus.PENDING,
            Exchange.version == exchange.version,
        )
        .values(
            status=ExchangeStatus.CANCELLED,
            version=exchange.version + 1,
            cancelled_by_user_id=actor_user_id,
            cancel_reason=reason[:255],
            cancelled_at=now,
            updated_at=now,
        )
    )
    if ex_res.rowcount != 1:
        raise ConflictError(f"Exchange {exchange.id} changed state concurrently.")

    # Release items back to AVAILABLE in sorted id order
    item_ids = sorted(p.item_id for p in participants)
    item_stmt = select(Item).where(Item.id.in_(item_ids)).order_by(Item.id)
    if _supports_for_update(db):
        item_stmt = item_stmt.with_for_update()
    for item in db.scalars(item_stmt).all():
        item_res = db.execute(
            update(Item)
            .where(
                Item.id == item.id,
                Item.status == ItemStatus.RESERVED,
                Item.version == item.version,
            )
            .values(status=ItemStatus.AVAILABLE, version=item.version + 1, updated_at=now)
        )
        if item_res.rowcount != 1:
            raise ConflictError(f"Failed to release item #{item.id} due to concurrent modification.")

    # Release offers back to OPEN (or cancel just the withdrawing user's offer)
    offer_ids = sorted(p.offer_id for p in participants)
    offer_stmt = select(TradeOffer).where(TradeOffer.id.in_(offer_ids)).order_by(TradeOffer.id)
    if _supports_for_update(db):
        offer_stmt = offer_stmt.with_for_update()
    for offer in db.scalars(offer_stmt).all():
        new_status = (
            OfferStatus.CANCELLED
            if withdraw_offer and actor_offer_id is not None and offer.id == actor_offer_id
            else OfferStatus.OPEN
        )
        offer_res = db.execute(
            update(TradeOffer)
            .where(
                TradeOffer.id == offer.id,
                TradeOffer.status == OfferStatus.LOCKED,
                TradeOffer.version == offer.version,
            )
            .values(status=new_status, version=offer.version + 1, updated_at=now)
        )
        if offer_res.rowcount != 1:
            raise ConflictError(f"Failed to update offer #{offer.id} due to concurrent modification.")

    detail = f"{reason}. Released items {item_ids}."
    if actor_user_id is not None:
        detail = f"By user #{actor_user_id}: {detail}"
    if withdraw_offer:
        detail += " Cancelling user withdrew their offer."

    _log_event(
        db,
        event_type=event_type,
        detail=detail,
        exchange_id=exchange.id,
        actor_user_id=actor_user_id,
    )
    return item_ids


def expire_stale_exchanges(db: Session) -> dict:
    """Cancel all PENDING exchanges past expires_at and free their locked items/offers."""
    now = utcnow()
    stale_ids = list(
        db.scalars(
            select(Exchange.id)
            .where(
                Exchange.status == ExchangeStatus.PENDING,
                Exchange.expires_at.is_not(None),
                Exchange.expires_at <= now,
            )
            .order_by(Exchange.id)
        ).all()
    )

    expired_ids: list[int] = []
    released_items: list[int] = []

    for ex_id in stale_ids:
        try:
            _begin_write_transaction(db)
            stmt = select(Exchange).where(Exchange.id == ex_id)
            if _supports_for_update(db):
                stmt = stmt.with_for_update()
            exchange = db.scalar(stmt)
            if (
                exchange is None
                or exchange.status != ExchangeStatus.PENDING
                or exchange.expires_at is None
                or exchange.expires_at > now
            ):
                db.rollback()
                continue

            items = _release_exchange_locked(
                db=db,
                exchange=exchange,
                reason="Expired before all participants confirmed",
                now=now,
                event_type="EXCHANGE_EXPIRED",
                actor_user_id=None,
                withdraw_offer=False,
            )
            db.commit()
            expired_ids.append(ex_id)
            released_items.extend(items)
        except ConflictError:
            # Another request confirmed or cancelled it just before we locked it
            db.rollback()
            continue
        except Exception:
            db.rollback()
            raise

    return {
        "expired_count": len(expired_ids),
        "expired_exchange_ids": expired_ids,
        "released_item_ids": sorted(set(released_items)),
    }


def get_exchange_by_id(db: Session, exchange_id: int) -> Exchange:
    """Load an exchange with participants, users, items, and audit events."""
    stmt = (
        select(Exchange)
        .options(
            joinedload(Exchange.participants).joinedload(ExchangeParticipant.from_user),
            joinedload(Exchange.participants).joinedload(ExchangeParticipant.to_user),
            joinedload(Exchange.participants).joinedload(ExchangeParticipant.item),
            joinedload(Exchange.events),
        )
        .where(Exchange.id == exchange_id)
    )
    exchange = db.scalars(stmt).unique().first()
    if exchange is None:
        raise NotFoundError(f"Exchange {exchange_id} not found.")
    return exchange


def serialize_exchange(exchange: Exchange) -> ExchangeRead:
    """Convert an Exchange ORM entity (with loaded relations) into ExchangeRead."""
    return ExchangeRead(
        id=exchange.id,
        cycle_length=exchange.cycle_length,
        status=exchange.status,
        version=exchange.version,
        initiated_by_user_id=exchange.initiated_by_user_id,
        cancelled_by_user_id=exchange.cancelled_by_user_id,
        cancel_reason=exchange.cancel_reason,
        created_at=exchange.created_at,
        updated_at=exchange.updated_at,
        completed_at=exchange.completed_at,
        cancelled_at=exchange.cancelled_at,
        expires_at=exchange.expires_at,
        participants=[
            ExchangeParticipantRead(
                id=p.id,
                offer_id=p.offer_id,
                from_user_id=p.from_user_id,
                from_username=p.from_user.username if p.from_user else None,
                to_user_id=p.to_user_id,
                to_username=p.to_user.username if p.to_user else None,
                item_id=p.item_id,
                item_title=p.item.title if p.item else None,
                step_order=p.step_order,
                confirmed=p.confirmed,
                confirmed_at=p.confirmed_at,
            )
            for p in exchange.participants
        ],
        events=[ExchangeEventRead.model_validate(ev) for ev in exchange.events],
    )


def list_exchanges(db: Session, status: ExchangeStatus | None = None) -> list[Exchange]:
    """List exchanges ordered newest first."""
    stmt = (
        select(Exchange)
        .options(
            joinedload(Exchange.participants).joinedload(ExchangeParticipant.from_user),
            joinedload(Exchange.participants).joinedload(ExchangeParticipant.to_user),
            joinedload(Exchange.participants).joinedload(ExchangeParticipant.item),
            joinedload(Exchange.events),
        )
        .order_by(Exchange.id.desc())
    )
    if status is not None:
        stmt = stmt.where(Exchange.status == status)
    return list(db.scalars(stmt).unique().all())


def summarize_user_conflicts(db: Session) -> dict[int, int]:
    """Count how many active OPEN offers target each available item (contention metric)."""
    rows = db.scalars(select(TradeOffer.requested_item_id).where(TradeOffer.status == OfferStatus.OPEN)).all()
    counts: dict[int, int] = defaultdict(int)
    for item_id in rows:
        counts[item_id] += 1
    return dict(counts)
