"""Directed graph and cycle detection for 2-way / 3-way (up to 5-way) trades.

Each node is an available item and each directed edge (A -> B) is an open offer
saying "owner of A wants item B". A valid trade is a simple cycle where every
item and user appears only once.

Example:
    Alice's Guitar -> Bob's Camera -> Carol's Bike -> Alice's Guitar
"""

from collections import defaultdict
from dataclasses import dataclass
import hashlib


@dataclass(frozen=True)
class OfferEdge:
    offer_id: int
    from_item_id: int
    to_item_id: int
    from_user_id: int
    to_user_id: int
    from_item_title: str = ""
    to_item_title: str = ""
    from_username: str = ""
    to_username: str = ""
    note: str = ""


@dataclass(frozen=True)
class ExchangeCycle:
    cycle_id: str
    edges: tuple[OfferEdge, ...]

    @property
    def cycle_length(self) -> int:
        return len(self.edges)

    @property
    def offer_ids(self) -> list[int]:
        return [edge.offer_id for edge in self.edges]

    @property
    def item_ids(self) -> list[int]:
        return [edge.from_item_id for edge in self.edges]

    @property
    def user_ids(self) -> list[int]:
        return [edge.from_user_id for edge in self.edges]


class ExchangeGraph:
    def __init__(self, edges: list[OfferEdge]) -> None:
        self.edges: list[OfferEdge] = list(edges)
        self.adjacency: dict[int, list[OfferEdge]] = defaultdict(list)
        for edge in self.edges:
            if edge.from_item_id == edge.to_item_id:
                continue
            if edge.from_user_id == edge.to_user_id:
                continue
            self.adjacency[edge.from_item_id].append(edge)

        # Keep order consistent so output doesn't jump around between requests
        for item_id in self.adjacency:
            self.adjacency[item_id].sort(key=lambda e: (e.to_item_id, e.offer_id))

    def find_cycles(
        self,
        max_cycle_length: int = 3,
        min_cycle_length: int = 2,
        include_user_id: int | None = None,
        include_item_id: int | None = None,
    ) -> list[ExchangeCycle]:
        """Find unique simple directed cycles between min and max length."""
        if max_cycle_length < min_cycle_length or min_cycle_length < 2:
            return []

        cycles: list[ExchangeCycle] = []
        seen_signatures: set[tuple[int, ...]] = set()
        start_nodes = sorted(self.adjacency.keys())

        def dfs(
            start_item: int,
            current_item: int,
            path_edges: list[OfferEdge],
            visited_items: set[int],
            visited_users: set[int],
        ) -> None:
            for edge in self.adjacency.get(current_item, ()):
                next_item = edge.to_item_id

                # Closed back to the starting item
                if next_item == start_item:
                    candidate = path_edges + [edge]
                    if len(candidate) >= min_cycle_length:
                        signature = tuple(e.offer_id for e in candidate)
                        if signature not in seen_signatures:
                            seen_signatures.add(signature)
                            cycles.append(
                                ExchangeCycle(
                                    cycle_id=_build_cycle_id(signature),
                                    edges=tuple(candidate),
                                )
                            )
                    continue

                # Skip smaller ids so we don't report the same cycle rotated (A-B-C vs B-C-A)
                if next_item < start_item:
                    continue

                if len(path_edges) + 1 >= max_cycle_length:
                    continue

                # Don't repeat an item or a user inside the same cycle
                if next_item in visited_items or edge.to_user_id in visited_users:
                    continue

                visited_items.add(next_item)
                visited_users.add(edge.to_user_id)
                path_edges.append(edge)
                dfs(start_item, next_item, path_edges, visited_items, visited_users)
                path_edges.pop()
                visited_items.remove(next_item)
                visited_users.remove(edge.to_user_id)

        for start_item in start_nodes:
            edges_from_start = self.adjacency[start_item]
            if not edges_from_start:
                continue
            start_user = edges_from_start[0].from_user_id
            dfs(
                start_item=start_item,
                current_item=start_item,
                path_edges=[],
                visited_items={start_item},
                visited_users={start_user},
            )

        if include_user_id is not None:
            cycles = [c for c in cycles if include_user_id in c.user_ids]
        if include_item_id is not None:
            cycles = [c for c in cycles if include_item_id in c.item_ids]

        cycles.sort(key=lambda c: (c.cycle_length, c.offer_ids))
        return cycles


def validate_cycle_edges(edges: list[OfferEdge], max_cycle_length: int = 5) -> list[OfferEdge]:
    """Check that the selected offers form one connected cycle and return them in order."""
    if len(edges) < 2:
        raise ValueError("An exchange cycle must include at least 2 offers.")
    if len(edges) > max_cycle_length:
        raise ValueError(f"Exchange cycle length exceeds maximum allowed ({max_cycle_length}).")

    by_from_item: dict[int, OfferEdge] = {}
    seen_users: set[int] = set()

    for edge in edges:
        if edge.from_item_id == edge.to_item_id:
            raise ValueError(f"Offer {edge.offer_id} cannot trade an item for itself.")
        if edge.from_user_id == edge.to_user_id:
            raise ValueError(f"Offer {edge.offer_id} cannot trade between items owned by the same user.")
        if edge.from_item_id in by_from_item:
            raise ValueError(f"Multiple offers in the cycle originate from item {edge.from_item_id}.")
        if edge.from_user_id in seen_users:
            raise ValueError(f"User {edge.from_user_id} appears more than once in the proposed cycle.")
        by_from_item[edge.from_item_id] = edge
        seen_users.add(edge.from_user_id)

    start_item = min(by_from_item.keys())
    ordered: list[OfferEdge] = []
    current_item = start_item
    visited: set[int] = set()

    for _ in range(len(edges)):
        if current_item in visited:
            raise ValueError("Selected offers contain a smaller sub-cycle rather than one connected cycle.")
        edge = by_from_item.get(current_item)
        if edge is None:
            raise ValueError("Selected offers do not form a closed directed cycle.")
        visited.add(current_item)
        ordered.append(edge)
        current_item = edge.to_item_id

    if current_item != start_item:
        raise ValueError("Selected offers do not close back to the starting item.")

    return ordered


def format_cycle_summary(cycle: ExchangeCycle) -> str:
    parts = [
        f"{e.from_username or f'User#{e.from_user_id}'}({e.from_item_title or f'Item#{e.from_item_id}'})"
        for e in cycle.edges
    ]
    parts.append(parts[0])
    return " -> ".join(parts)


def _build_cycle_id(offer_ids: tuple[int, ...]) -> str:
    digest = hashlib.sha1(",".join(map(str, offer_ids)).encode("utf-8")).hexdigest()[:10]
    return f"cyc_{digest}"
