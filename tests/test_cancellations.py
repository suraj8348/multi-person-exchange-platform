"""Tests for offer cancellations, pending exchange cancellations, and state invariants."""

from fastapi.testclient import TestClient


def test_cancel_open_offer_removes_cycle_from_graph(client: TestClient, three_way_setup: dict):
    headers = three_way_setup["headers"]
    offer_1_id = three_way_setup["offer_ids"][0]

    assert client.get("/api/cycles").json()["three_way_exchanges"] == 1

    # Non-owner cannot cancel Alice's offer
    forbidden = client.post(f"/api/offers/{offer_1_id}/cancel", headers=headers["bob"])
    assert forbidden.status_code == 403

    # Owner cancels -> offer becomes CANCELLED, cycle disappears
    res = client.post(f"/api/offers/{offer_1_id}/cancel", headers=headers["alice"])
    assert res.status_code == 200
    assert res.json()["status"] == "CANCELLED"
    assert client.get("/api/cycles").json()["three_way_exchanges"] == 0

    # Double cancellation -> 409 Conflict
    again = client.post(f"/api/offers/{offer_1_id}/cancel", headers=headers["alice"])
    assert again.status_code == 409


def test_cancel_pending_exchange_releases_items_and_restores_offers(
    client: TestClient, three_way_setup: dict
):
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]
    offer_ids = three_way_setup["offer_ids"]

    ex = client.post(
        "/api/exchanges",
        json={"offer_ids": offer_ids},
        headers=headers["alice"],
    ).json()

    # While locked, individual offer cancellation must fail with 409 Conflict
    locked_cancel = client.post(f"/api/offers/{offer_ids[1]}/cancel", headers=headers["bob"])
    assert locked_cancel.status_code == 409
    assert str(ex["id"]) in locked_cancel.json()["detail"]

    # Bob cancels without withdrawing -> all 3 return to AVAILABLE / OPEN
    cancel_res = client.post(
        f"/api/exchanges/{ex['id']}/cancel",
        json={"reason": "Need a few days", "withdraw_offer": False},
        headers=headers["bob"],
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"

    for item in items.values():
        assert client.get(f"/api/items/{item['id']}").json()["status"] == "AVAILABLE"
    for oid in offer_ids:
        assert client.get(f"/api/offers/{oid}").json()["status"] == "OPEN"

    # Confirming a cancelled exchange -> 409 Conflict
    late_confirm = client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["carol"])
    assert late_confirm.status_code == 409

    # Cancelling again -> 409 Conflict
    double_cancel = client.post(f"/api/exchanges/{ex['id']}/cancel", headers=headers["alice"])
    assert double_cancel.status_code == 409


def test_cancel_with_withdraw_offer_only_cancels_actors_offer(
    client: TestClient, three_way_setup: dict
):
    headers = three_way_setup["headers"]
    offer_ids = three_way_setup["offer_ids"]

    ex = client.post(
        "/api/exchanges",
        json={"offer_ids": offer_ids},
        headers=headers["alice"],
    ).json()

    res = client.post(
        f"/api/exchanges/{ex['id']}/cancel",
        json={"reason": "Sold bike locally", "withdraw_offer": True},
        headers=headers["carol"],
    )
    assert res.status_code == 200
    assert client.get(f"/api/offers/{offer_ids[0]}").json()["status"] == "OPEN"
    assert client.get(f"/api/offers/{offer_ids[1]}").json()["status"] == "OPEN"
    assert client.get(f"/api/offers/{offer_ids[2]}").json()["status"] == "CANCELLED"
    assert client.get("/api/cycles").json()["total_cycles"] == 0


def test_cannot_cancel_completed_exchange(client: TestClient, three_way_setup: dict):
    headers = three_way_setup["headers"]
    ex = client.post(
        "/api/exchanges",
        json={"offer_ids": three_way_setup["offer_ids"]},
        headers=headers["alice"],
    ).json()

    client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["bob"])
    final = client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["carol"])
    assert final.json()["status"] == "COMPLETED"

    late_cancel = client.post(f"/api/exchanges/{ex['id']}/cancel", headers=headers["alice"])
    assert late_cancel.status_code == 409
