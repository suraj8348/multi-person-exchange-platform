"""End-to-end REST API tests for graph matching, validation, and 3-way execution."""

from fastapi.testclient import TestClient

from tests.conftest import register_user


def test_health_endpoint(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_complete_three_way_exchange_rotates_ownership_and_cancels_competing_offers(
    client: TestClient, three_way_setup: dict
):
    users = three_way_setup["users"]
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]
    offer_ids = three_way_setup["offer_ids"]

    frank, h_frank = register_user(client, "frank", "frank@test.com", "Frank")
    drone = client.post(
        "/api/items", json={"title": "Drone", "estimated_value": 350}, headers=h_frank
    ).json()
    competing_offer = client.post(
        "/api/offers",
        json={"offered_item_id": drone["id"], "requested_item_id": items["camera"]["id"]},
        headers=h_frank,
    ).json()

    # Graph detects the 3-way cycle even though zero 2-way direct swaps exist
    cycles_res = client.get("/api/cycles?max_cycle_length=3")
    assert cycles_res.status_code == 200
    cycles_data = cycles_res.json()
    assert cycles_data["direct_swaps"] == 0
    assert cycles_data["three_way_exchanges"] == 1
    assert set(cycles_data["cycles"][0]["offer_ids"]) == set(offer_ids)

    # Check recipient mapping: Alice gives Guitar to Carol, Bob gives Camera to Alice, Carol gives Bike to Bob
    steps_by_from = {s["from_user_id"]: s for s in cycles_data["cycles"][0]["steps"]}
    assert steps_by_from[users["alice"]["id"]]["to_user_id"] == users["carol"]["id"]
    assert steps_by_from[users["bob"]["id"]]["to_user_id"] == users["alice"]["id"]
    assert steps_by_from[users["carol"]["id"]]["to_user_id"] == users["bob"]["id"]
    assert steps_by_from[users["alice"]["id"]]["receives_item_id"] == items["camera"]["id"]

    # Alice proposes & locks the 3-way cycle (auto-confirms Alice)
    prop = client.post(
        "/api/exchanges",
        json={"offer_ids": offer_ids, "auto_confirm_initiator": True},
        headers=headers["alice"],
    )
    assert prop.status_code == 201
    ex = prop.json()
    assert ex["status"] == "PENDING"
    assert ex["cycle_length"] == 3

    # Bob confirms -> still PENDING
    c1 = client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["bob"])
    assert c1.status_code == 200
    assert c1.json()["status"] == "PENDING"

    # Carol confirms -> COMPLETED & ownership rotates
    c2 = client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["carol"])
    assert c2.status_code == 200
    assert c2.json()["status"] == "COMPLETED"

    guitar_after = client.get(f"/api/items/{items['guitar']['id']}").json()
    camera_after = client.get(f"/api/items/{items['camera']['id']}").json()
    bike_after = client.get(f"/api/items/{items['bike']['id']}").json()

    assert guitar_after["owner_id"] == users["carol"]["id"]
    assert camera_after["owner_id"] == users["alice"]["id"]
    assert bike_after["owner_id"] == users["bob"]["id"]
    assert guitar_after["status"] == camera_after["status"] == bike_after["status"] == "EXCHANGED"

    # Frank's competing offer targeting Bob's traded Camera must be auto-cancelled
    competing_after = client.get(f"/api/offers/{competing_offer['id']}").json()
    assert competing_after["status"] == "CANCELLED"
    assert client.get(f"/api/items/{drone['id']}").json()["status"] == "AVAILABLE"


def test_validation_and_ownership_errors(client: TestClient, three_way_setup: dict):
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]

    # Offering someone else's item -> 403
    bad_owner = client.post(
        "/api/offers",
        json={"offered_item_id": items["camera"]["id"], "requested_item_id": items["bike"]["id"]},
        headers=headers["alice"],
    )
    assert bad_owner.status_code == 403

    # Self-trade -> 400
    self_trade = client.post(
        "/api/offers",
        json={"offered_item_id": items["guitar"]["id"], "requested_item_id": items["guitar"]["id"]},
        headers=headers["alice"],
    )
    assert self_trade.status_code == 400

    # Duplicate open offer -> 409
    dup_offer = client.post(
        "/api/offers",
        json={"offered_item_id": items["guitar"]["id"], "requested_item_id": items["camera"]["id"]},
        headers=headers["alice"],
    )
    assert dup_offer.status_code == 409
