from app.services.cwe_graph import (
    bfs,
    build_adjacency,
    shortest_path,
)


def test_undirected_and_duplicate_edges():
    graph = build_adjacency([
        (1, 2), (1, 2), (2, 1)
    ])

    assert graph == {1: {2}, 2: {1}}
    assert shortest_path(graph, 2, 1) == [2, 1]


def test_bfs_distances_with_cycle():
    graph = build_adjacency([
        (1, 2), (2, 3), (3, 1), (3, 4)
    ])

    distances, _ = bfs(graph, 1)

    assert distances == {
        1: 0,
        2: 1,
        3: 1,
        4: 2,
    }


def test_shortest_path():
    graph = build_adjacency([
        (1, 2), (2, 3), (3, 4), (1, 4)
    ])

    assert shortest_path(graph, 1, 4) == [1, 4]


def test_deterministic_equal_paths():
    graph = build_adjacency([
        (1, 3), (3, 4), (1, 2), (2, 4)
    ])

    assert shortest_path(graph, 1, 4) == [1, 2, 4]


def test_unreachable():
    graph = build_adjacency([
        (1, 2), (3, 4)
    ])

    assert shortest_path(graph, 1, 4) is None


def test_isolated_vertex():
    assert shortest_path({}, 1, 1) == [1]
    assert shortest_path({}, 1, 2) is None
