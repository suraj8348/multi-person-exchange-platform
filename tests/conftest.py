"""Pytest fixtures supporting both local SQLite WAL and real MySQL 8 (TEST_DATABASE_URL)."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, create_db_engine, get_db
from app.main import create_app


def register_user(client: TestClient, username: str, email: str, display_name: str, password: str = "password123") -> tuple[dict, dict]:
    """Register a user via /api/auth/register and return (user_dict, auth_headers)."""
    res = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "display_name": display_name,
            "password": password,
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    return body["user"], headers


@pytest.fixture()
def test_engine(tmp_path: Path):
    env_url = os.getenv("TEST_DATABASE_URL")
    if env_url:
        db_url = env_url
    else:
        db_file = tmp_path / "test_exchange.db"
        db_url = f"sqlite:///{db_file.as_posix()}"

    engine = create_db_engine(database_url=db_url, echo=False)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def session_factory(test_engine):
    return sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)


@pytest.fixture()
def db_session(session_factory) -> Generator[Session, None, None]:
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def app(session_factory):
    os.environ["AUTO_SEED"] = "false"
    os.environ["AUTO_CREATE_TABLES"] = "false"
    from app.config import get_settings

    get_settings.cache_clear()
    application = create_app()

    def _override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    application.dependency_overrides[get_db] = _override_get_db
    yield application
    application.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture()
def client(app) -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def three_way_setup(client: TestClient) -> dict:
    """Create Alice(Guitar), Bob(Camera), Carol(Bike) forming a 3-way cycle with JWT headers."""
    alice, h_alice = register_user(client, "alice", "alice@test.com", "Alice")
    bob, h_bob = register_user(client, "bob", "bob@test.com", "Bob")
    carol, h_carol = register_user(client, "carol", "carol@test.com", "Carol")

    guitar = client.post(
        "/api/items", json={"title": "Guitar", "estimated_value": 200}, headers=h_alice
    ).json()
    camera = client.post(
        "/api/items", json={"title": "Camera", "estimated_value": 300}, headers=h_bob
    ).json()
    bike = client.post(
        "/api/items", json={"title": "Bike", "estimated_value": 250}, headers=h_carol
    ).json()

    offer_1 = client.post(
        "/api/offers",
        json={"offered_item_id": guitar["id"], "requested_item_id": camera["id"]},
        headers=h_alice,
    ).json()
    offer_2 = client.post(
        "/api/offers",
        json={"offered_item_id": camera["id"], "requested_item_id": bike["id"]},
        headers=h_bob,
    ).json()
    offer_3 = client.post(
        "/api/offers",
        json={"offered_item_id": bike["id"], "requested_item_id": guitar["id"]},
        headers=h_carol,
    ).json()

    return {
        "users": {"alice": alice, "bob": bob, "carol": carol},
        "headers": {"alice": h_alice, "bob": h_bob, "carol": h_carol},
        "items": {"guitar": guitar, "camera": camera, "bike": bike},
        "offers": [offer_1, offer_2, offer_3],
        "offer_ids": [offer_1["id"], offer_2["id"], offer_3["id"]],
    }
