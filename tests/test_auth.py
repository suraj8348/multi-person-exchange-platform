"""Tests for user registration, PBKDF2 password verification, and JWT enforcement."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import jwt

from app.config import get_settings
from tests.conftest import register_user


def test_register_login_and_me_flow(client: TestClient):
    user, headers = register_user(client, "maya", "maya@test.com", "Maya Lin", "secret123")
    assert "password_hash" not in user
    assert "password" not in user

    # Duplicate registration returns 409
    dup = client.post(
        "/api/auth/register",
        json={"username": "maya", "email": "other@test.com", "display_name": "Maya2", "password": "secret123"},
    )
    assert dup.status_code == 409

    # Wrong password returns 401
    bad_login = client.post("/api/auth/login", json={"username": "maya", "password": "wrongpassword"})
    assert bad_login.status_code == 401

    # Valid login returns bearer token
    ok_login = client.post("/api/auth/login", json={"username": "maya", "password": "secret123"})
    assert ok_login.status_code == 200
    assert ok_login.json()["token_type"] == "bearer"

    # /api/auth/me works with valid token
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "maya"
    assert "password_hash" not in me.json()

    # Public /api/users never exposes password_hash
    users = client.get("/api/users").json()
    assert all("password_hash" not in u for u in users)


def test_protected_endpoints_reject_missing_invalid_and_expired_tokens(client: TestClient):
    # Missing Authorization header -> 401
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/items", json={"title": "Laptop"}).status_code == 401
    assert client.post("/api/offers", json={"offered_item_id": 1, "requested_item_id": 2}).status_code == 401
    assert client.post("/api/offers/1/cancel").status_code == 401
    assert client.post("/api/exchanges", json={"offer_ids": [1, 2]}).status_code == 401
    assert client.post("/api/exchanges/1/confirm").status_code == 401
    assert client.post("/api/exchanges/1/cancel").status_code == 401

    # Garbage token -> 401
    bad_headers = {"Authorization": "Bearer not-a-real-jwt"}
    assert client.get("/api/auth/me", headers=bad_headers).status_code == 401

    # Expired token -> 401
    settings = get_settings()
    expired_token = jwt.encode(
        {
            "sub": "1",
            "username": "ghost",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    expired_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert expired_res.status_code == 401
    assert "expired" in expired_res.json()["detail"].lower()


def test_authenticated_user_cannot_act_as_another_user(client: TestClient, three_way_setup: dict):
    headers = three_way_setup["headers"]
    offer_1_id = three_way_setup["offer_ids"][0]  # belongs to Alice

    # Bob tries to cancel Alice's offer using Bob's valid JWT -> 403
    res = client.post(f"/api/offers/{offer_1_id}/cancel", headers=headers["bob"])
    assert res.status_code == 403
