"""Tests for pending exchange expiry (expires_at) and stale lock cleanup."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import threading

from fastapi.testclient import TestClient

from app.models import Exchange, utcnow
from tests.conftest import register_user


def _force_expire(session_factory, exchange_id: int) -> None:
    """Move an exchange's expires_at into the past so tests don't have to sleep."""
    with session_factory() as db:
        ex = db.get(Exchange, exchange_id)
        assert ex is not None
        ex.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()


def test_new_exchange_sets_expires_at(client: TestClient, three_way_setup: dict):
    res = client.post(
        "/api/exchanges",
        json={"offer_ids": three_way_setup["offer_ids"], "ttl_minutes": 15},
        headers=three_way_setup["headers"]["alice"],
    )
    assert res.status_code == 201
    assert res.json()["expires_at"] is not None


def test_expire_endpoint_releases_stale_items_and_keeps_active_ones(
    client: TestClient, session_factory, three_way_setup: dict
):
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]
    offer_ids = three_way_setup["offer_ids"]

    _david, h_david = register_user(client, "david", "david@test.com", "David")
    _eve, h_eve = register_user(client, "eve", "eve@test.com", "Eve")
    kb = client.post("/api/items", json={"title": "Keyboard"}, headers=h_david).json()
    mon = client.post("/api/items", json={"title": "Monitor"}, headers=h_eve).json()
    o_d = client.post(
        "/api/offers",
        json={"offered_item_id": kb["id"], "requested_item_id": mon["id"]},
        headers=h_david,
    ).json()
    o_e = client.post(
        "/api/offers",
        json={"offered_item_id": mon["id"], "requested_item_id": kb["id"]},
        headers=h_eve,
    ).json()

    stale_ex = client.post(
        "/api/exchanges", json={"offer_ids": offer_ids}, headers=headers["alice"]
    ).json()
    active_ex = client.post(
        "/api/exchanges", json={"offer_ids": [o_d["id"], o_e["id"]]}, headers=h_david
    ).json()

    _force_expire(session_factory, stale_ex["id"])

    cleanup = client.post("/api/exchanges/expire")
    assert cleanup.status_code == 200
    body = cleanup.json()
    assert body["expired_count"] == 1
    assert body["expired_exchange_ids"] == [stale_ex["id"]]
    assert set(body["released_item_ids"]) == {
        items["guitar"]["id"],
        items["camera"]["id"],
        items["bike"]["id"],
    }

    stale_after = client.get(f"/api/exchanges/{stale_ex['id']}").json()
    assert stale_after["status"] == "CANCELLED"
    assert any(ev["event_type"] == "EXCHANGE_EXPIRED" for ev in stale_after["events"])

    for item in items.values():
        assert client.get(f"/api/items/{item['id']}").json()["status"] == "AVAILABLE"
    for oid in offer_ids:
        assert client.get(f"/api/offers/{oid}").json()["status"] == "OPEN"

    assert client.get(f"/api/exchanges/{active_ex['id']}").json()["status"] == "PENDING"
    assert client.get(f"/api/items/{kb['id']}").json()["status"] == "RESERVED"


def test_confirm_after_expiry_returns_409_and_releases_items(
    client: TestClient, session_factory, three_way_setup: dict
):
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]
    offer_ids = three_way_setup["offer_ids"]

    ex = client.post(
        "/api/exchanges", json={"offer_ids": offer_ids}, headers=headers["alice"]
    ).json()
    _force_expire(session_factory, ex["id"])

    confirm_res = client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["bob"])
    assert confirm_res.status_code == 409
    assert "expired" in confirm_res.json()["detail"].lower()

    assert client.get(f"/api/exchanges/{ex['id']}").json()["status"] == "CANCELLED"
    for item in items.values():
        assert client.get(f"/api/items/{item['id']}").json()["status"] == "AVAILABLE"
    for oid in offer_ids:
        assert client.get(f"/api/offers/{oid}").json()["status"] == "OPEN"


def test_expire_vs_confirm_race_stays_consistent(
    app, client: TestClient, session_factory, three_way_setup: dict
):
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]

    ex = client.post(
        "/api/exchanges", json={"offer_ids": three_way_setup["offer_ids"]}, headers=headers["alice"]
    ).json()
    client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["bob"])
    _force_expire(session_factory, ex["id"])

    barrier = threading.Barrier(2)

    def try_confirm():
        with TestClient(app) as c:
            barrier.wait()
            return c.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["carol"]).status_code

    def try_expire():
        with TestClient(app) as c:
            barrier.wait()
            return c.post("/api/exchanges/expire").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(try_confirm)
        f2 = pool.submit(try_expire)
        assert f1.result() == 409
        assert f2.result() == 200

    assert client.get(f"/api/exchanges/{ex['id']}").json()["status"] == "CANCELLED"
    for item in items.values():
        assert client.get(f"/api/items/{item['id']}").json()["status"] == "AVAILABLE"
