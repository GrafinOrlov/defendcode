from collections import defaultdict, deque
from collections.abc import Iterable


def build_adjacency(
    edges: Iterable[tuple[int, int]],
) -> dict[int, set[int]]:
    adjacency = defaultdict(set)

    for source, target in edges:
        adjacency[source].add(target)
        adjacency[target].add(source)

    return dict(adjacency)


def bfs(
    adjacency: dict[int, set[int]],
    source: int,
) -> tuple[dict[int, int], dict[int, int | None]]:
    distances = {source: 0}
    parents: dict[int, int | None] = {source: None}

    queue = deque([source])

    while queue:
        current = queue.popleft()

        for neighbor in sorted(
            adjacency.get(current, set())
        ):
            if neighbor in distances:
                continue

            distances[neighbor] = distances[current] + 1
            parents[neighbor] = current

            queue.append(neighbor)

    return distances, parents


def shortest_path(
    adjacency: dict[int, set[int]],
    source: int,
    target: int,
) -> list[int] | None:
    _, parents = bfs(adjacency, source)

    if target not in parents:
        return None

    path = []
    current: int | None = target

    while current is not None:
        path.append(current)
        current = parents[current]

    path.reverse()

    return path
