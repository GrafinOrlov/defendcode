from app.services.recommendations import (
    AttemptStats,
    TopicProgress,
    recommend,
)

from app.services.cwe_graph import build_adjacency


def topic(
    id, cwe, theory=False,
    passed=False, attempt=None,
):
    return TopicProgress(
        id,
        f"topic-{id}",
        f"Topic {id}",
        cwe,
        theory,
        passed,
        attempt,
    )


def test_cold_start_preserves_curriculum_order():
    result = recommend(
        [topic(2, 79), topic(1, 89)],
        {},
    )

    assert result["anchor"] is None

    assert [
        t["slug"] for t in result["items"]
    ] == ["topic-2", "topic-1"]

    assert all(
        t["priority"] == 0
        for t in result["items"]
    )


def test_errors_and_graph_distance():
    failed = AttemptStats(1, 33, 1, 3, False)

    graph = build_adjacency([
        (89, 100),
        (100, 79),
    ])

    result = recommend([
        topic(1, 89, theory=True, attempt=failed),
        topic(2, 79),
        topic(3, 352),
    ], graph)

    first, second, third = result["items"]

    assert first["priority"] == 90
    assert first["next_action"] == "quiz"

    assert second["distance"] == 2
    assert second["priority"] == 16.67

    assert third["distance"] is None
    assert third["graph_points"] == 0


def test_completed_topics_are_excluded():
    result = recommend([
        topic(1, 89, True, True),
    ], {})

    assert result["items"] == []
    assert result["completed_topics"] == 1


def test_passed_quiz_with_unread_theory():
    attempt = AttemptStats(2, 100, 3, 3, True)

    result = recommend([
        topic(1, 89, passed=True, attempt=attempt),
    ], {})

    item = result["items"][0]

    assert item["next_action"] == "theory"
    assert item["error_points"] == 0


def test_latest_unresolved_failure_is_anchor():
    older = AttemptStats(1, 0, 0, 3, False)
    newer = AttemptStats(2, 33, 1, 3, False)
    passed = AttemptStats(3, 100, 3, 3, True)

    result = recommend([
        topic(1, 89, attempt=older),
        topic(2, 79, attempt=newer),
        topic(3, 352, True, True, passed),
    ], {})

    assert result["anchor"]["cwe_id"] == 79

    assert (
        result["anchor"]["reason"]
        == "failed_quiz"
    )


def test_recent_theory_without_attempts():
    graph = build_adjacency([
        (89, 79),
    ])

    result = recommend([
        topic(1, 89),
        topic(2, 79, theory=True),
    ], graph, recent_theory_id=2)

    assert (
        result["anchor"]["reason"]
        == "recent_theory"
    )

    assert result["items"][0]["priority"] == 70
    assert result["items"][1]["priority"] == 25


def test_failed_retry_after_pass_does_not_add_error_points():
    attempt = AttemptStats(2, 0, 0, 3, False)

    result = recommend([
        topic(1, 89, passed=True, attempt=attempt),
    ], {})

    assert result["items"][0]["error_points"] == 0

    assert (
        result["anchor"]["reason"]
        == "recent_quiz"
    )
