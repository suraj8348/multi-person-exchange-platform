"""Multi-threaded tests for simultaneous requests, cancellations, and locking."""

from concurrent.futures import ThreadPoolExecutor
import threading

from fastapi.testclient import TestClient

from tests.conftest import register_user


def test_simultaneous_requests_for_same_cycle_allow_exactly_one(app, client: TestClient, three_way_setup: dict):
    h_alice = three_way_setup["headers"]["alice"]
    offer_ids = three_way_setup["offer_ids"]
    num_threads = 5
    barrier = threading.Barrier(num_threads)

    def worker(idx: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            resp = local_client.post(
                "/api/exchanges",
                json={"offer_ids": offer_ids if idx % 2 == 0 else list(reversed(offer_ids))},
                headers=h_alice,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=num_threads) as pool:
        statuses = list(pool.map(worker, range(num_threads)))

    assert statuses.count(201) == 1, f"Expected exactly one winner, got {statuses}"
    assert statuses.count(409) == num_threads - 1, f"Expected remaining conflicts, got {statuses}"
    assert len(client.get("/api/exchanges").json()) == 1


def test_simultaneous_overlapping_cycles_competing_for_shared_item(app, client: TestClient, three_way_setup: dict):
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]
    cycle_a_offers = three_way_setup["offer_ids"]

    _frank, h_frank = register_user(client, "frank", "frank@test.com", "Frank")
    drone = client.post(
        "/api/items", json={"title": "Drone", "estimated_value": 340}, headers=h_frank
    ).json()
    offer_f_to_cam = client.post(
        "/api/offers",
        json={"offered_item_id": drone["id"], "requested_item_id": items["camera"]["id"]},
        headers=h_frank,
    ).json()
    offer_bike_to_drone = client.post(
        "/api/offers",
        json={"offered_item_id": items["bike"]["id"], "requested_item_id": drone["id"]},
        headers=headers["carol"],
    ).json()
    cycle_b_offers = [offer_f_to_cam["id"], cycle_a_offers[1], offer_bike_to_drone["id"]]

    barrier = threading.Barrier(2)

    def propose(payload: dict, hdrs: dict) -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            return local_client.post("/api/exchanges", json=payload, headers=hdrs).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(propose, {"offer_ids": cycle_a_offers}, headers["alice"])
        f2 = pool.submit(propose, {"offer_ids": cycle_b_offers}, h_frank)
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [201, 409]
    assert len(client.get("/api/exchanges").json()) == 1

    all_items = client.get("/api/items").json()
    assert sum(1 for i in all_items if i["status"] == "RESERVED") == 3
    assert sum(1 for i in all_items if i["status"] == "AVAILABLE") == 1


def test_confirm_vs_cancel_race_leaves_consistent_state(app, client: TestClient, three_way_setup: dict):
    users = three_way_setup["users"]
    headers = three_way_setup["headers"]
    items = three_way_setup["items"]

    ex = client.post(
        "/api/exchanges",
        json={"offer_ids": three_way_setup["offer_ids"]},
        headers=headers["alice"],
    ).json()
    assert client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["bob"]).status_code == 200

    barrier = threading.Barrier(2)

    def do_confirm() -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            return local_client.post(f"/api/exchanges/{ex['id']}/confirm", headers=headers["carol"]).status_code

    def do_cancel() -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            return local_client.post(f"/api/exchanges/{ex['id']}/cancel", headers=headers["alice"]).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_confirm = pool.submit(do_confirm)
        f_cancel = pool.submit(do_cancel)
        statuses = sorted([f_confirm.result(), f_cancel.result()])

    assert statuses == [200, 409]

    final_ex = client.get(f"/api/exchanges/{ex['id']}").json()
    guitar = client.get(f"/api/items/{items['guitar']['id']}").json()
    camera = client.get(f"/api/items/{items['camera']['id']}").json()
    bike = client.get(f"/api/items/{items['bike']['id']}").json()

    if final_ex["status"] == "COMPLETED":
        assert guitar["owner_id"] == users["carol"]["id"]
        assert camera["owner_id"] == users["alice"]["id"]
        assert bike["owner_id"] == users["bob"]["id"]
        assert {guitar["status"], camera["status"], bike["status"]} == {"EXCHANGED"}
    else:
        assert final_ex["status"] == "CANCELLED"
        assert guitar["owner_id"] == users["alice"]["id"]
        assert camera["owner_id"] == users["bob"]["id"]
        assert bike["owner_id"] == users["carol"]["id"]
        assert {guitar["status"], camera["status"], bike["status"]} == {"AVAILABLE"}


def test_simultaneous_duplicate_offers_allow_exactly_one(app, client: TestClient):
    _alice, h_alice = register_user(client, "alice", "alice@test.com", "Alice")
    _bob, h_bob = register_user(client, "bob", "bob@test.com", "Bob")
    item_a = client.post("/api/items", json={"title": "Watch"}, headers=h_alice).json()
    item_b = client.post("/api/items", json={"title": "Tablet"}, headers=h_bob).json()

    n = 4
    barrier = threading.Barrier(n)

    def create_dup(_i: int) -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            return local_client.post(
                "/api/offers",
                json={"offered_item_id": item_a["id"], "requested_item_id": item_b["id"]},
                headers=h_alice,
            ).status_code

    with ThreadPoolExecutor(max_workers=n) as pool:
        statuses = list(pool.map(create_dup, range(n)))

    assert statuses.count(201) == 1
    assert statuses.count(409) == n - 1


def test_simultaneous_double_cancel_allows_exactly_one(app, client: TestClient, three_way_setup: dict):
    headers = three_way_setup["headers"]
    ex = client.post(
        "/api/exchanges",
        json={"offer_ids": three_way_setup["offer_ids"]},
        headers=headers["alice"],
    ).json()

    barrier = threading.Barrier(2)

    def cancel_as(hdrs: dict) -> int:
        with TestClient(app) as local_client:
            barrier.wait()
            return local_client.post(f"/api/exchanges/{ex['id']}/cancel", headers=hdrs).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(cancel_as, headers["alice"])
        f2 = pool.submit(cancel_as, headers["bob"])
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [200, 409]
    assert client.get(f"/api/exchanges/{ex['id']}").json()["status"] == "CANCELLED"
