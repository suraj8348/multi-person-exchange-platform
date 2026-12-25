"""Sample demo data loaded when the database is empty."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models import Item, ItemCondition, ItemStatus, OfferStatus, TradeOffer, User

DEMO_PASSWORD = "password123"


def seed_demo_data(db: Session) -> bool:
    # Includes:
    # - 3-way cycle: Alice (Guitar) -> Bob (Camera) -> Carol (Bike) -> Alice
    # - Extra demand on Camera from Frank (Drone) to test overlapping cycles
    # - Simple 2-way swap: David (Keyboard) <-> Eve (Monitor)
    # Demo users share password "password123" (hashed with PBKDF2-SHA256)
    existing = db.scalar(select(User.id).limit(1))
    if existing is not None:
        return False

    pw_hash = hash_password(DEMO_PASSWORD)
    users = {
        "alice": User(username="alice", email="alice@example.com", display_name="Alice Patel", password_hash=pw_hash),
        "bob": User(username="bob", email="bob@example.com", display_name="Bob Sharma", password_hash=pw_hash),
        "carol": User(username="carol", email="carol@example.com", display_name="Carol Verma", password_hash=pw_hash),
        "david": User(username="david", email="david@example.com", display_name="David Nair", password_hash=pw_hash),
        "eve": User(username="eve", email="eve@example.com", display_name="Eve Rao", password_hash=pw_hash),
        "frank": User(username="frank", email="frank@example.com", display_name="Frank Iyer", password_hash=pw_hash),
    }
    db.add_all(users.values())
    db.flush()

    items = {
        "guitar": Item(
            owner_id=users["alice"].id,
            title="Acoustic Guitar",
            description="Yamaha F310 acoustic guitar with padded gig bag.",
            category="Music",
            condition=ItemCondition.LIKE_NEW,
            estimated_value=220.00,
            status=ItemStatus.AVAILABLE,
        ),
        "camera": Item(
            owner_id=users["bob"].id,
            title="Mirrorless Camera",
            description="Compact 24MP mirrorless body with 16-50mm kit lens.",
            category="Photography",
            condition=ItemCondition.GOOD,
            estimated_value=380.00,
            status=ItemStatus.AVAILABLE,
        ),
        "bike": Item(
            owner_id=users["carol"].id,
            title="City Road Bike",
            description="Lightweight aluminum commuter bicycle, 21-speed.",
            category="Sports",
            condition=ItemCondition.GOOD,
            estimated_value=310.00,
            status=ItemStatus.AVAILABLE,
        ),
        "keyboard": Item(
            owner_id=users["david"].id,
            title="Mechanical Keyboard",
            description="Hot-swappable 75% tactile mechanical keyboard.",
            category="Electronics",
            condition=ItemCondition.LIKE_NEW,
            estimated_value=140.00,
            status=ItemStatus.AVAILABLE,
        ),
        "monitor": Item(
            owner_id=users["eve"].id,
            title="27\" IPS Monitor",
            description="QHD 75Hz USB-C monitor suitable for coding and design.",
            category="Electronics",
            condition=ItemCondition.GOOD,
            estimated_value=230.00,
            status=ItemStatus.AVAILABLE,
        ),
        "drone": Item(
            owner_id=users["frank"].id,
            title="Mini Camera Drone",
            description="Foldable 4K camera drone with spare batteries.",
            category="Photography",
            condition=ItemCondition.LIKE_NEW,
            estimated_value=340.00,
            status=ItemStatus.AVAILABLE,
        ),
    }
    db.add_all(items.values())
    db.flush()

    offers = [
        # Primary 3-way exchange cycle (no direct swap possible!)
        TradeOffer(
            user_id=users["alice"].id,
            offered_item_id=items["guitar"].id,
            requested_item_id=items["camera"].id,
            note="Happy to include extra strings for the camera.",
            status=OfferStatus.OPEN,
        ),
        TradeOffer(
            user_id=users["bob"].id,
            offered_item_id=items["camera"].id,
            requested_item_id=items["bike"].id,
            note="Looking for a reliable bike for weekend rides.",
            status=OfferStatus.OPEN,
        ),
        TradeOffer(
            user_id=users["carol"].id,
            offered_item_id=items["bike"].id,
            requested_item_id=items["guitar"].id,
            note="Starting guitar lessons, bike is tuned up!",
            status=OfferStatus.OPEN,
        ),
        # Competing demand on the Camera & Bike -> overlapping 3-way cycle!
        TradeOffer(
            user_id=users["frank"].id,
            offered_item_id=items["drone"].id,
            requested_item_id=items["camera"].id,
            note="Also interested in the Mirrorless Camera.",
            status=OfferStatus.OPEN,
        ),
        TradeOffer(
            user_id=users["carol"].id,
            offered_item_id=items["bike"].id,
            requested_item_id=items["drone"].id,
            note="Backup option if the guitar trade falls through.",
            status=OfferStatus.OPEN,
        ),
        # Direct 2-way swap
        TradeOffer(
            user_id=users["david"].id,
            offered_item_id=items["keyboard"].id,
            requested_item_id=items["monitor"].id,
            note="Upgrading my home office setup.",
            status=OfferStatus.OPEN,
        ),
        TradeOffer(
            user_id=users["eve"].id,
            offered_item_id=items["monitor"].id,
            requested_item_id=items["keyboard"].id,
            note="Switching to a laptop-only desk setup.",
            status=OfferStatus.OPEN,
        ),
    ]
    db.add_all(offers)
    db.commit()
    return True
