from datetime import datetime, timedelta, timezone

import pytest

from app.services.cwe_graph import build_adjacency
from app.services.recommendations import (
    AttemptStats,
    TopicProgress,
    lab_counts,
    recommend,
)


BASE_TIME = datetime(2026, 1, 1, tzinfo=timezone.utc)


def attempt(errors=0, total=3, minute=0):
    return AttemptStats(
        created_at=BASE_TIME + timedelta(minutes=minute),
        passed=errors == 0,
        errors=errors,
        total=total,
    )


def topic(id=1, cwe=89, **changes):
    values = dict(
        id=id,
        slug=f'topic-{id}',
        title=f'Topic {id}',
        cwe_id=cwe,
        theory_completed=False,
        quiz_passed=False,
        lab_passed=False,
    )
    return TopicProgress(**(values | changes))


def test_cold_start_preserves_curriculum_order():
    result = recommend([topic(2, 79), topic()], {})
    assert result['anchor'] is None
    assert [t['slug'] for t in result['items']] == ['topic-2', 'topic-1']
    assert all(t['priority'] == 0 for t in result['items'])


def test_theory_and_quiz_do_not_complete_topic():
    result = recommend([topic(
        theory_completed=True,
        quiz_passed=True,
        quiz=attempt(),
    )], {})
    item = result['items'][0]
    assert result['completed_topics'] == 0
    assert item['next_action'] == 'lab'
    assert item['priority'] == 70


def test_all_three_steps_complete_topic():
    result = recommend([topic(
        theory_completed=True,
        quiz_passed=True,
        lab_passed=True,
    )], {})
    assert result['items'] == []
    assert result['completed_topics'] == 1


def test_quiz_error_formula_still_gives_90():
    result = recommend([topic(
        theory_completed=True,
        quiz=attempt(errors=2),
    )], {})
    assert result['items'][0]['priority'] == 90
    assert result['items'][0]['error_basis'] == 'quiz'


def test_lab_errors_and_practice_action():
    result = recommend([topic(
        theory_completed=True,
        quiz_passed=True,
        lab=attempt(errors=2, total=4),
    )], {})
    item = result['items'][0]
    assert result['anchor']['reason'] == 'failed_lab'
    assert item['next_action'] == 'lab'
    assert item['error_points'] == 15
    assert item['priority'] == 85


def test_errors_are_not_summed_twice():
    result = recommend([topic(
        theory_completed=True,
        quiz=attempt(errors=1),
        lab=attempt(errors=2, total=4),
    )], {})
    item = result['items'][0]
    assert item['error_points'] == 15
    assert item['error_basis'] == 'lab'
    assert item['next_action'] == 'quiz'


def test_anchor_uses_time_across_attempt_types():
    result = recommend([
        topic(1, 89, quiz=attempt(errors=1, minute=2)),
        topic(2, 79, lab=attempt(errors=1, minute=1)),
    ], {})
    assert result['anchor']['cwe_id'] == 89
    assert result['anchor']['reason'] == 'failed_quiz'


def test_failed_retry_does_not_cancel_passed_lab():
    result = recommend([topic(
        lab_passed=True,
        lab=attempt(errors=3),
    )], {})
    item = result['items'][0]
    assert item['lab_passed'] is True
    assert item['error_points'] == 0
    assert item['next_action'] == 'theory'
    assert result['anchor']['reason'] == 'recent_lab'


def test_graph_distance_and_unreachable_vertex():
    graph = build_adjacency([(89, 100), (100, 79)])
    result = recommend([
        topic(1, 89, quiz=attempt(errors=1)),
        topic(2, 79),
        topic(3, 352),
    ], graph)
    items = {item['cwe_id']: item for item in result['items']}
    assert items[79]['distance'] == 2
    assert items[79]['graph_points'] == 16.67
    assert items[352]['distance'] is None
    assert items[352]['graph_points'] == 0


def test_theory_can_be_anchor_without_attempts():
    result = recommend([
        topic(theory_completed=True),
    ], {}, recent_theory_id=1)
    assert result['anchor']['reason'] == 'recent_theory'
    assert result['items'][0]['priority'] == 70


@pytest.mark.parametrize('feedback,expected', [
    ([{'group': 'syntax', 'passed': False}], (1, 1)),
    ([
        {'group': 'syntax', 'passed': True},
        {'group': 'functional', 'passed': True},
        {'group': 'security', 'passed': False},
    ], (1, 2)),
    ([], (0, 0)),
])
def test_lab_feedback_counts(feedback, expected):
    assert lab_counts(feedback) == expected


def test_empty_course():
    result = recommend([], {})
    assert result['items'] == []
    assert result['total_topics'] == 0