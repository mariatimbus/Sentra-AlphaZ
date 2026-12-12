"""Internal, offline routing on an explicit local graph snapshot."""
from dataclasses import dataclass, field
from heapq import heappop, heappush
from math import hypot, isfinite
from types import MappingProxyType
from typing import Mapping


def _identifier(value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("graph identifiers must be non-empty strings")


def _finite_number(value: float, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        number = float(value)
    except OverflowError:
        raise ValueError(f"{name} must be a finite number") from None
    if not isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    return number


@dataclass(frozen=True)
class Node:
    id: str
    coordinates: tuple[float, float] | None = None
    closed: bool = False

    def __post_init__(self):
        _identifier(self.id)
        if not isinstance(self.closed, bool):
            raise ValueError("closed must be a boolean")
        if self.coordinates is not None:
            if not isinstance(self.coordinates, tuple) or len(self.coordinates) != 2:
                raise ValueError("coordinates must be a planar (x, y) tuple")
            object.__setattr__(self, "coordinates", tuple(
                _finite_number(value, "coordinate") for value in self.coordinates
            ))


@dataclass(frozen=True)
class Edge:
    id: str
    origin: str
    destination: str
    cost: float
    bidirectional: bool = False
    closed: bool = False
    congestion: float = 0.0

    def __post_init__(self):
        for value in (self.id, self.origin, self.destination):
            _identifier(value)
        if not isinstance(self.closed, bool) or not isinstance(self.bidirectional, bool):
            raise ValueError("edge flags must be booleans")
        cost = _finite_number(self.cost, "traversal cost")
        congestion = _finite_number(self.congestion, "congestion penalty")
        if cost < 0 or congestion < 0 or not isfinite(cost + congestion):
            raise ValueError("cost and congestion must be non-negative with a finite sum")
        object.__setattr__(self, "cost", cost)
        object.__setattr__(self, "congestion", congestion)

    @property
    def total_cost(self) -> float:
        return self.cost + self.congestion


@dataclass(frozen=True)
class Graph:
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    _by_id: Mapping[str, Node] = field(init=False, repr=False, compare=False)
    _neighbors: Mapping[str, tuple[tuple[str, Edge], ...]] = field(
        init=False, repr=False, compare=False)

    def __post_init__(self):
        nodes, edges = tuple(self.nodes), tuple(self.edges)
        by_id = {}
        for node in nodes:
            if not isinstance(node, Node) or node.id in by_id:
                raise ValueError("graph nodes must be Node values with unique IDs")
            by_id[node.id] = node
        neighbors = {node.id: [] for node in nodes if not node.closed}
        edge_ids = set()
        for edge in edges:
            if not isinstance(edge, Edge) or edge.id in edge_ids:
                raise ValueError("graph edges must be Edge values with unique IDs")
            edge_ids.add(edge.id)
            if edge.origin not in by_id or edge.destination not in by_id:
                raise ValueError(f"edge {edge.id!r} references an unknown node")
            if edge.closed or edge.origin not in neighbors or edge.destination not in neighbors:
                continue
            neighbors[edge.origin].append((edge.destination, edge))
            if edge.bidirectional and edge.origin != edge.destination:
                neighbors[edge.destination].append((edge.origin, edge))
        object.__setattr__(self, "nodes", nodes)
        object.__setattr__(self, "edges", edges)
        object.__setattr__(self, "_by_id", MappingProxyType(by_id))
        object.__setattr__(self, "_neighbors", MappingProxyType({
            node: tuple(sorted(arcs, key=lambda arc: (arc[0], arc[1].id)))
            for node, arcs in neighbors.items()
        }))


@dataclass(frozen=True)
class Route:
    path: tuple[str, ...]
    edge_ids: tuple[str, ...]
    total_cost: float


def _distance(left: tuple[float, float], right: tuple[float, float]) -> float:
    return hypot(left[0] - right[0], left[1] - right[1])


def _heuristic(graph: Graph, destination: str) -> dict[str, float]:
    """Scale planar distance by a lower bound on cost per coordinate unit."""
    coordinates = {node: graph._by_id[node].coordinates for node in graph._neighbors}
    if any(point is None for point in coordinates.values()):
        return {}
    scale = float("inf")
    for node, arcs in graph._neighbors.items():
        for adjacent, edge in arcs:
            span = _distance(coordinates[node], coordinates[adjacent])
            if span > 0:
                scale = min(scale, edge.cost / span)
    if not isfinite(scale) or scale <= 0:
        return {}
    goal = coordinates[destination]
    estimates = {node: scale * _distance(point, goal) for node, point in coordinates.items()}
    if not all(isfinite(estimate) for estimate in estimates.values()):
        return {}
    # Guard the computed bound against floating-point rounding on actual arcs.
    for node, arcs in graph._neighbors.items():
        if any(estimates[node] > edge.total_cost + estimates[adjacent]
               for adjacent, edge in arcs):
            return {}
    return estimates


def _search(graph: Graph, origin: str, destination: str, *, informed: bool) -> Route | None:
    for node in (origin, destination):
        if node not in graph._by_id:
            raise KeyError(f"unknown routing node {node!r}")
    if origin not in graph._neighbors or destination not in graph._neighbors:
        return None
    if origin == destination:
        return Route((origin,), (), 0.0)

    heuristic = _heuristic(graph, destination) if informed else {}
    frontier = [(heuristic.get(origin, 0.0), 0.0, origin)]
    best = {origin: 0.0}
    previous = {}
    while frontier:
        _, cost, node = heappop(frontier)
        if cost != best[node]:
            continue
        if node == destination:
            if not isfinite(cost):
                raise OverflowError("route cost exceeds the finite numeric range")
            path, edges = [node], []
            while node != origin:
                node, edge_id = previous[node]
                path.append(node)
                edges.append(edge_id)
            return Route(tuple(reversed(path)), tuple(reversed(edges)), cost)
        for adjacent, edge in graph._neighbors[node]:
            candidate = cost + edge.total_cost
            if adjacent not in best or candidate < best[adjacent]:
                best[adjacent] = candidate
                previous[adjacent] = (node, edge.id)
                heappush(frontier, (candidate + heuristic.get(adjacent, 0.0), candidate, adjacent))
    return None


def dijkstra(graph: Graph, origin: str, destination: str) -> Route | None:
    """Return a minimum-cost open route, or None if either end is inaccessible."""
    return _search(graph, origin, destination, informed=False)


def astar(graph: Graph, origin: str, destination: str) -> Route | None:
    """Use a certified geometric lower bound when the graph supports one."""
    return _search(graph, origin, destination, informed=True)
