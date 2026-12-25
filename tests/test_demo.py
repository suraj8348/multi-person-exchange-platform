"""Smoke test for demo seeder and directed graph snapshot endpoint."""

from fastapi.testclient import TestClient

from app.seed import seed_demo_data


def test_seed_demo_data_and_graph_endpoint(db_session, client: TestClient):
    # First seed inserts 6 users, 6 items, 7 offers; second call is idempotent.
    assert seed_demo_data(db_session) is True
    assert seed_demo_data(db_session) is False

    res = client.get("/api/graph?max_cycle_length=3")
    assert res.status_code == 200
    data = res.json()
    assert data["stats"]["available_items"] == 6
    assert data["stats"]["open_offers"] == 7
    assert data["stats"]["direct_swaps"] == 1
    assert data["stats"]["three_way_exchanges"] == 2
    assert len(data["nodes"]) == 6
    assert len(data["edges"]) == 7

    # Interactive HTML UI is served at root and /favicon.ico does not 404.
    html = client.get("/")
    assert html.status_code == 200
    assert "CycleSwap" in html.text
    assert client.get("/favicon.ico").status_code == 204
