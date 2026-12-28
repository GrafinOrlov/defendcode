from dataclasses import dataclass
from datetime import datetime, timezone

from app.services.cwe_graph import bfs


@dataclass(frozen=True)
class AttemptStats:
    created_at: datetime
    passed: bool
    errors: int
    total: int

    @property
    def error_ratio(self) -> float:
        return self.errors / self.total if self.total else 0.0


@dataclass(frozen=True)
class TopicProgress:
    id: int
    slug: str
    title: str
    cwe_id: int
    theory_completed: bool
    quiz_passed: bool
    lab_passed: bool
    quiz: AttemptStats | None = None
    lab: AttemptStats | None = None


def lab_counts(feedback: list[dict]) -> tuple[int, int]:
    checks = [
        item for item in feedback
        if item.get('group') in {'functional', 'security'}
    ]

    if not checks:
        checks = [
            item for item in feedback
            if item.get('group') == 'syntax'
        ]

    return (
        sum(item.get('passed') is not True for item in checks),
        len(checks),
    )


def attempt_summary(attempt: AttemptStats | None):
    if attempt is None:
        return None

    return {
        'errors': attempt.errors,
        'total': attempt.total,
        'passed': attempt.passed,
    }


def recommend(
    topics: list[TopicProgress],
    adjacency: dict[int, set[int]],
    recent_theory_id: int | None = None,
):
    events = []
    unresolved = []

    for topic in topics:
        for kind, attempt, completed in (
            ('quiz', topic.quiz, topic.quiz_passed),
            ('lab', topic.lab, topic.lab_passed),
        ):
            if attempt is None:
                continue

            moment = attempt.created_at
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)

            event = (moment, topic.id, kind, topic)
            events.append(event)

            if not completed and not attempt.passed:
                unresolved.append(event)

    anchor = None
    reason = None
    candidates = unresolved or events

    if candidates:
        _, _, kind, anchor = max(
            candidates,
            key=lambda event: event[:3],
        )
        reason = f'{"failed" if unresolved else "recent"}_{kind}'
    else:
        anchor = next(
            (t for t in topics if t.id == recent_theory_id),
            None,
        )
        if anchor:
            reason = 'recent_theory'

    distances = bfs(adjacency, anchor.cwe_id)[0] if anchor else {}
    items = []

    for topic in topics:
        if topic.theory_completed and topic.quiz_passed and topic.lab_passed:
            continue

        action = (
            'theory' if not topic.theory_completed
            else 'quiz' if not topic.quiz_passed
            else 'lab'
        )

        error_sources = [
            (kind, attempt.error_ratio)
            for kind, attempt, completed in (
                ('quiz', topic.quiz, topic.quiz_passed),
                ('lab', topic.lab, topic.lab_passed),
            )
            if attempt is not None
            and not completed
            and not attempt.passed
        ]

        basis, ratio = max(
            error_sources,
            key=lambda pair: pair[1],
            default=(None, 0.0),
        )

        distance = distances.get(topic.cwe_id)
        graph_points = 50 / (1 + distance) if distance is not None else 0
        error_points = 30 * ratio
        readiness = 20 if action in {'quiz', 'lab'} else 0

        items.append({
            'slug': topic.slug,
            'title': topic.title,
            'cwe_id': topic.cwe_id,
            'theory_completed': topic.theory_completed,
            'quiz_passed': topic.quiz_passed,
            'lab_passed': topic.lab_passed,
            'next_action': action,
            'quiz_attempt': attempt_summary(topic.quiz),
            'lab_attempt': attempt_summary(topic.lab),
            'distance': distance,
            'error_basis': basis if ratio > 0 else None,
            'graph_points': round(graph_points, 2),
            'error_points': round(error_points, 2),
            'readiness_points': readiness,
            'priority': round(graph_points + error_points + readiness, 2),
        })

    items.sort(key=lambda item: -item['priority'])

    return {
        'anchor': {
            'slug': anchor.slug,
            'title': anchor.title,
            'cwe_id': anchor.cwe_id,
            'reason': reason,
        } if anchor else None,
        'total_topics': len(topics),
        'completed_topics': len(topics) - len(items),
        'items': items,
    }
