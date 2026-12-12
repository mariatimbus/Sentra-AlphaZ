from dataclasses import replace
from random import Random

import pytest

from sentra_ai.routing import Edge, Graph, Node, Route, _heuristic, astar, dijkstra


@pytest.fixture
def synthetic_graph():
    # Fictional planar points, with costs in arbitrary units.
    return Graph(
        nodes=(Node("A", (0, 0)), Node("B", (1, 0)),
               Node("C", (0, 1)), Node("D", (2, 0))),
        edges=(Edge("ab", "A", "B", 1, bidirectional=True), Edge("bd", "B", "D", 1),
               Edge("ac", "A", "C", 2), Edge("cd", "C", "D", 2)),
    )


@pytest.mark.parametrize("route", [dijkstra, astar])
def test_routes_on_small_synthetic_graph_offline(route, synthetic_graph):
    assert route(synthetic_graph, "A", "D") == Route(("A", "B", "D"), ("ab", "bd"), 2)
    assert route(synthetic_graph, "B", "A") == Route(("B", "A"), ("ab",), 1)
    assert route(synthetic_graph, "D", "A") is None


@pytest.mark.parametrize("change", ["edge closure", "node closure", "congestion", "base cost"])
@pytest.mark.parametrize("route", [dijkstra, astar])
def test_new_snapshot_recalculates_while_original_stays_available(route, synthetic_graph, change):
    graph = synthetic_graph
    if change == "node closure":
        updated = replace(graph, nodes=tuple(
            replace(n, closed=True) if n.id == "B" else n for n in graph.nodes))
    else:
        fields = {"edge closure": {"closed": True}, "congestion": {"congestion": 3},
                  "base cost": {"cost": 4}}[change]
        updated = replace(graph, edges=tuple(
            replace(e, **fields) if e.id == "ab" else e for e in graph.edges))
    assert route(updated, "A", "D") == Route(("A", "C", "D"), ("ac", "cd"), 4)
    assert route(graph, "A", "D").total_cost == 2


@pytest.mark.parametrize("route", [dijkstra, astar])
def test_parallel_edges_and_winning_penalty_are_in_result(route):
    graph = Graph((Node("A"), Node("B")), (
        Edge("a", "A", "B", 0, closed=True),
        Edge("b", "A", "B", 2, congestion=2),
        Edge("c", "A", "B", 2, congestion=1.5),
    ))
    assert route(graph, "A", "B") == Route(("A", "B"), ("c",), 3.5)


@pytest.mark.parametrize("route", [dijkstra, astar])
def test_closed_endpoints_disconnected_node_and_identical_ends(route):
    graph = Graph((Node("A"), Node("B", closed=True), Node("C")), (
        Edge("ab", "A", "B", 1, bidirectional=True),
    ))
    assert route(graph, "A", "B") is None
    assert route(graph, "B", "A") is None
    assert route(graph, "B", "B") is None
    assert route(graph, "A", "C") is None
    assert route(graph, "A", "A") == Route(("A",), (), 0)
    with pytest.raises(KeyError, match="missing"):
        route(graph, "B", "missing")


@pytest.mark.parametrize("route", [dijkstra, astar])
def test_equal_cost_ties_are_stable_across_input_orders(route):
    nodes = tuple(Node(n) for n in "ABCD")
    edges = (Edge("ac", "A", "C", 1), Edge("bd", "B", "D", 1),
             Edge("ab2", "A", "B", 1), Edge("cd", "C", "D", 1), Edge("ab1", "A", "B", 1))
    expected = Route(("A", "B", "D"), ("ab1", "bd"), 2)
    assert route(Graph(nodes, edges), "A", "D") == expected
    assert route(Graph(nodes[::-1], edges[::-1]), "A", "D") == expected


def test_heuristic_is_consistent_and_falls_back_when_uncertified(synthetic_graph):
    graph = synthetic_graph
    estimates = _heuristic(graph, "D")
    assert estimates["A"] > 0
    assert estimates["D"] == 0
    for origin, arcs in graph._neighbors.items():
        for destination, edge in arcs:
            assert estimates[origin] <= edge.total_cost + estimates[destination]
    without_point = replace(graph, nodes=(Node("A"), *graph.nodes[1:]))
    zero_cost = replace(graph, edges=(replace(graph.edges[0], cost=0), *graph.edges[1:]))
    for fallback in (without_point, zero_cost):
        assert _heuristic(fallback, "D") == {}
        assert astar(fallback, "A", "D") == dijkstra(fallback, "A", "D")


@pytest.mark.parametrize("field", ["cost", "congestion"])
@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, "1"])
def test_invalid_edge_weights_are_rejected(field, value):
    fields = {"cost": 1, field: value}
    with pytest.raises(ValueError):
        Edge("ab", "A", "B", **fields)


def test_bad_ids_coordinates_and_graph_references_are_rejected():
    with pytest.raises(ValueError, match="identifier"):
        Node(" ")
    with pytest.raises(ValueError, match="coordinate"):
        Node("A", (0, float("nan")))
    with pytest.raises(ValueError, match="unique IDs"):
        Graph((Node("A"), Node("A")), ())
    edge = Edge("ab", "A", "B", 1)
    with pytest.raises(ValueError, match="unknown node"):
        Graph((Node("A"),), (edge,))
    with pytest.raises(ValueError, match="unique IDs"):
        Graph((Node("A"), Node("B")), (edge, edge))
    with pytest.raises(ValueError, match="finite sum"):
        replace(edge, cost=1e308, congestion=1e308)


@pytest.mark.parametrize("route", [dijkstra, astar])
def test_overflow_is_explicit_and_does_not_hide_finite_alternatives(route):
    graph = Graph(tuple(Node(n) for n in "ABC"), (
        Edge("ab", "A", "B", 1e308), Edge("bc", "B", "C", 1e308),
    ))
    with pytest.raises(OverflowError, match="route cost"):
        route(graph, "A", "C")
    alternate = replace(graph, edges=(*graph.edges, Edge("ac", "A", "C", 1.5e308)))
    assert route(alternate, "A", "C").edge_ids == ("ac",)


def test_both_algorithms_match_small_independent_bellman_ford_oracle():
    rng = Random(318)
    nodes = tuple(Node(str(i), (i % 3, i // 3)) for i in range(6))
    for _ in range(8):
        edges = tuple(
            Edge(f"{a.id}-{b.id}", a.id, b.id, rng.randrange(1, 10),
                 closed=rng.random() < 0.2, congestion=rng.randrange(4))
            for a in nodes for b in nodes if a != b and rng.random() < 0.35
        )
        graph = Graph(nodes, edges)
        edge_by_id = {e.id: e for e in edges}
        for origin in nodes:
            expected = dict.fromkeys((n.id for n in nodes), float("inf"))
            expected[origin.id] = 0
            for _ in range(len(nodes) - 1):
                for e in edges:
                    if not e.closed:
                        expected[e.destination] = min(
                            expected[e.destination], expected[e.origin] + e.cost + e.congestion)
            for destination in nodes:
                for route in (dijkstra, astar):
                    result = route(graph, origin.id, destination.id)
                    cost = expected[destination.id]
                    if cost == float("inf"):
                        assert result is None
                    else:
                        assert result.total_cost == cost
                        assert (result.path[0], result.path[-1]) == (origin.id, destination.id)
                        traversed = [edge_by_id[edge_id] for edge_id in result.edge_ids]
                        assert all(not e.closed for e in traversed)
                        assert [(e.origin, e.destination) for e in traversed] == list(
                            zip(result.path, result.path[1:]))
                        assert sum(e.cost + e.congestion for e in traversed) == cost
