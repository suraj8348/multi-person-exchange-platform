"""Unit tests for directed-graph representation and cycle detection."""

import pytest

from app.graph import ExchangeGraph, OfferEdge, validate_cycle_edges


def _edge(offer_id: int, from_item: int, to_item: int, from_user: int, to_user: int) -> OfferEdge:
    return OfferEdge(
        offer_id=offer_id,
        from_item_id=from_item,
        to_item_id=to_item,
        from_user_id=from_user,
        to_user_id=to_user,
        from_item_title=f"Item{from_item}",
        to_item_title=f"Item{to_item}",
        from_username=f"user{from_user}",
        to_username=f"user{to_user}",
    )


def test_detects_direct_two_way_swap():
    graph = ExchangeGraph([_edge(1, 10, 20, 1, 2), _edge(2, 20, 10, 2, 1)])
    cycles = graph.find_cycles(max_cycle_length=3)
    assert len(cycles) == 1
    assert cycles[0].cycle_length == 2
    assert cycles[0].offer_ids == [1, 2]


def test_detects_three_way_cycle_without_duplicates():
    edges = [
        _edge(1, 1, 2, 101, 102),
        _edge(2, 2, 3, 102, 103),
        _edge(3, 3, 1, 103, 101),
    ]
    cycles = ExchangeGraph(edges).find_cycles(max_cycle_length=3)
    # Must return exactly ONE canonical cycle, not 3 rotated copies.
    assert len(cycles) == 1
    assert cycles[0].cycle_length == 3
    assert cycles[0].item_ids == [1, 2, 3]
    assert cycles[0].user_ids == [101, 102, 103]


def test_open_chain_returns_no_cycles():
    edges = [
        _edge(1, 1, 2, 10, 20),
        _edge(2, 2, 3, 20, 30),
        _edge(3, 3, 4, 30, 40),
    ]
    assert ExchangeGraph(edges).find_cycles(max_cycle_length=5) == []


def test_ignores_self_loops_and_same_user_edges():
    edges = [
        _edge(1, 1, 1, 10, 10),  # self-loop item
        _edge(2, 1, 2, 10, 10),  # same owner
        _edge(3, 2, 1, 10, 10),
    ]
    assert ExchangeGraph(edges).find_cycles(max_cycle_length=3) == []


def test_rejects_cycle_containing_same_user_twice():
    # User 10 owns items 1 and 3; cycle 1 -> 2 -> 3 -> 4 -> 1 visits user 10 twice.
    edges = [
        _edge(1, 1, 2, 10, 20),
        _edge(2, 2, 3, 20, 10),
        _edge(3, 3, 4, 10, 30),
        _edge(4, 4, 1, 30, 10),
    ]
    cycles = ExchangeGraph(edges).find_cycles(max_cycle_length=4)
    # Only valid 2-way subcycle involving distinct users (10 & 20) is allowed if closed;
    # the 4-way cycle visiting user 10 twice must NOT be returned.
    assert all(len(set(c.user_ids)) == c.cycle_length for c in cycles)


def test_detects_overlapping_three_way_cycles():
    # Cycle A: 1 -> 2 -> 3 -> 1  (Alice -> Bob -> Carol -> Alice)
    # Cycle B: 4 -> 2 -> 3 -> 4  (Frank -> Bob -> Carol -> Frank)
    edges = [
        _edge(1, 1, 2, 1, 2),
        _edge(2, 2, 3, 2, 3),
        _edge(3, 3, 1, 3, 1),
        _edge(4, 4, 2, 4, 2),
        _edge(5, 3, 4, 3, 4),
    ]
    cycles = ExchangeGraph(edges).find_cycles(max_cycle_length=3)
    assert len(cycles) == 2
    assert {tuple(c.offer_ids) for c in cycles} == {(1, 2, 3), (2, 5, 4)}


def test_filters_by_user_and_max_cycle_length():
    # A 4-way cycle should be ignored when max_cycle_length=3.
    edges = [
        _edge(1, 1, 2, 10, 20),
        _edge(2, 2, 3, 20, 30),
        _edge(3, 3, 4, 30, 40),
        _edge(4, 4, 1, 40, 10),
    ]
    graph = ExchangeGraph(edges)
    assert graph.find_cycles(max_cycle_length=3) == []
    four_way = graph.find_cycles(max_cycle_length=4)
    assert len(four_way) == 1
    assert four_way[0].cycle_length == 4
    assert len(graph.find_cycles(max_cycle_length=4, include_user_id=20)) == 1
    assert graph.find_cycles(max_cycle_length=4, include_user_id=999) == []


def test_validate_cycle_edges_orders_and_catches_invalid():
    # Pass edges out of order; validate_cycle_edges must sort consecutively.
    unordered = [
        _edge(3, 3, 1, 30, 10),
        _edge(1, 1, 2, 10, 20),
        _edge(2, 2, 3, 20, 30),
    ]
    ordered = validate_cycle_edges(unordered)
    assert [e.offer_id for e in ordered] == [1, 2, 3]

    # Disconnected two 2-way cycles must be rejected as one 4-way cycle.
    disjoint = [
        _edge(1, 1, 2, 10, 20),
        _edge(2, 2, 1, 20, 10),
        _edge(3, 3, 4, 30, 40),
        _edge(4, 4, 3, 40, 30),
    ]
    with pytest.raises(ValueError, match="sub-cycle"):
        validate_cycle_edges(disjoint, max_cycle_length=4)

    # Open path must be rejected.
    with pytest.raises(ValueError, match="do not close back"):
        validate_cycle_edges([_edge(1, 1, 2, 10, 20), _edge(2, 2, 3, 20, 30)])
