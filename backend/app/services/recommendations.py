from dataclasses import dataclass

from app.services.cwe_graph import bfs


@dataclass(frozen=True)
class AttemptStats:
    id: int
    score: int
    correct_answers: int
    total_questions: int
    passed: bool


@dataclass(frozen=True)
class TopicProgress:
    id: int
    slug: str
    title: str
    cwe_id: int
    theory_completed: bool
    quiz_passed: bool
    last_attempt: AttemptStats | None = None


def recommend(
    topics: list[TopicProgress],
    adjacency: dict[int, set[int]],
    recent_theory_id: int | None = None,
):
    attempted = [
        t for t in topics
        if t.last_attempt is not None
    ]

    failed = [
        t for t in attempted
        if not t.quiz_passed
        and not t.last_attempt.passed
    ]

    anchor = None
    anchor_reason = None

    if failed:
        anchor = max(
            failed,
            key=lambda t: t.last_attempt.id,
        )
        anchor_reason = "failed_quiz"

    elif attempted:
        anchor = max(
            attempted,
            key=lambda t: t.last_attempt.id,
        )
        anchor_reason = "recent_quiz"

    else:
        anchor = next(
            (
                t for t in topics
                if t.id == recent_theory_id
            ),
            None,
        )

        if anchor is not None:
            anchor_reason = "recent_theory"

    distances = (
        bfs(adjacency, anchor.cwe_id)[0]
        if anchor else {}
    )

    items = []

    for topic in topics:
        if topic.theory_completed and topic.quiz_passed:
            continue

        distance = distances.get(topic.cwe_id)

        graph_points = (
            50 / (1 + distance)
            if distance is not None
            else 0
        )

        attempt = topic.last_attempt

        errors = (
            attempt.total_questions - attempt.correct_answers
            if attempt else 0
        )

        error_points = (
            30 * errors / attempt.total_questions
            if attempt and not topic.quiz_passed
            else 0
        )

        readiness = (
            20
            if topic.theory_completed and not topic.quiz_passed
            else 0
        )

        items.append({
            "slug": topic.slug,
            "title": topic.title,
            "cwe_id": topic.cwe_id,

            "theory_completed": topic.theory_completed,
            "quiz_passed": topic.quiz_passed,

            "next_action": (
                "quiz"
                if topic.theory_completed
                else "theory"
            ),

            "last_score": attempt.score if attempt else None,
            "errors": errors if attempt else None,

            "total_questions": (
                attempt.total_questions if attempt else None
            ),

            "distance": distance,

            "graph_points": round(graph_points, 2),
            "error_points": round(error_points, 2),
            "readiness_points": readiness,

            "priority": round(
                graph_points + error_points + readiness,
                2,
            ),
        })

    items.sort(
        key=lambda item: -item["priority"]
    )

    return {
        "anchor": {
            "slug": anchor.slug,
            "title": anchor.title,
            "cwe_id": anchor.cwe_id,
            "reason": anchor_reason,
        } if anchor else None,

        "total_topics": len(topics),

        "completed_topics": len(topics) - len(items),

        "items": items,
    }
