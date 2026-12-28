import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text

from app.database import SessionLocal
from app.main import app
from app.models import (
    LabAttempt,
    LearningTopic,
    QuizAttempt,
    Role,
    TheoryCompletion,
    User,
)
from app.seed_learning import seed_learning
from app.services.lab_content import LABS, LAB_VERSION
from app.services.progress import (
    get_progress,
    level_info,
    reward_plan,
    sync_rewards,
)


@pytest.mark.parametrize(
    'xp,level',
    [
        (0, 1),
        (99, 1),
        (100, 2),
        (1549, 7),
        (1550, 8),
    ],
)
def test_level_boundaries(xp, level):
    assert level_info(xp)['number'] == level


def test_complete_reward_plan():
    topics = [
        dict(
            id=index,
            slug=slug,
            title=slug,
            theory_completed=True,
            quiz_passed=True,
            lab_passed=True,
        )
        for index, slug in enumerate(LABS, 1)
    ]

    rewards = reward_plan(topics)

    assert sum(
        row['points'] for row in rewards
    ) == 1550

    assert len({
        row['event_key'] for row in rewards
    }) == 25


def test_practice_required_for_topic_bonus():
    rewards = reward_plan([
        dict(
            id=1,
            slug='sql-injection',
            title='SQL',
            theory_completed=True,
            quiz_passed=True,
            lab_passed=False,
        )
    ])

    assert sum(
        row['points'] for row in rewards
    ) == 75

    assert {
        row['event_key'] for row in rewards
    } == {'theory:1', 'quiz:1'}


@pytest.fixture
def learner():
    if os.environ.get('POSTGRES_DB') != 'defendcode_test':
        raise RuntimeError(
            'Тесты допускаются только в defendcode_test'
        )

    with SessionLocal.begin() as db:
        seed_learning(db)

        role_id = db.scalar(
            select(Role.id)
            .where(Role.name == 'student')
        )

        user = User(
            email=f'{uuid4().hex}@example.com',
            full_name='XP Test',
            password_hash='unused',
            role_id=role_id,
        )

        db.add(user)
        db.flush()

        user_id = user.id

        topic_id = db.scalar(
            select(LearningTopic.id)
            .where(
                LearningTopic.slug == 'sql-injection'
            )
        )

    yield user_id, topic_id

    with SessionLocal.begin() as db:
        db.execute(
            delete(User)
            .where(User.id == user_id)
        )


def add_result(
    db,
    user_id,
    topic_id,
    kind,
    passed=True,
):
    common = dict(
        user_id=user_id,
        topic_id=topic_id,
    )

    if kind == 'theory':
        db.add(TheoryCompletion(**common))

    elif kind == 'quiz':
        db.add(QuizAttempt(
            **common,
            score=100 if passed else 0,
            correct_answers=3 if passed else 0,
            total_questions=3,
            passed=passed,
            feedback=[],
        ))

    else:
        db.add(LabAttempt(
            **common,
            task_version=LAB_VERSION,
            source='test fixture',
            passed=passed,
            feedback=[],
        ))


def test_reward_is_once_and_read_is_readonly(learner):
    user_id, topic_id = learner

    with SessionLocal.begin() as db:
        add_result(
            db, user_id, topic_id, 'theory',
        )

    with SessionLocal.begin() as db:
        assert get_progress(db, user_id)['xp'] == 0
        assert sync_rewards(db, user_id) == 25
        assert sync_rewards(db, user_id) == 0

    with SessionLocal() as db:
        assert get_progress(db, user_id)['xp'] == 25
        assert get_progress(db, user_id)['xp'] == 25


def test_rollback_removes_result_and_xp(learner):
    user_id, topic_id = learner

    with SessionLocal() as db:
        add_result(
            db, user_id, topic_id, 'theory',
        )

        assert sync_rewards(db, user_id) == 25

        db.rollback()

    with SessionLocal() as db:
        assert db.get(
            TheoryCompletion,
            (user_id, topic_id),
        ) is None

        assert get_progress(db, user_id)['xp'] == 0


def test_failed_attempts_award_nothing(learner):
    user_id, topic_id = learner

    with SessionLocal.begin() as db:
        add_result(
            db, user_id, topic_id, 'quiz',
            passed=False,
        )

        add_result(
            db, user_id, topic_id, 'lab',
            passed=False,
        )

        assert sync_rewards(db, user_id) == 0


def test_parallel_results_award_topic_bonus(learner):
    user_id, topic_id = learner

    with SessionLocal.begin() as db:
        add_result(
            db, user_id, topic_id, 'theory',
        )

        sync_rewards(db, user_id)

    barrier = Barrier(2)

    def finish(kind):
        with SessionLocal.begin() as db:
            db.execute(
                text("SET LOCAL lock_timeout = '5s'")
            )

            add_result(
                db, user_id, topic_id, kind,
            )

            db.flush()
            barrier.wait(timeout=10)

            return sync_rewards(db, user_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        added = list(
            pool.map(finish, ['quiz', 'lab'])
        )

    assert sum(added) == 200

    with SessionLocal() as db:
        result = get_progress(db, user_id)

        assert result['xp'] == 225
        assert result['completed_steps'] == 3
        assert len(result['events']) == 4


def test_full_course_and_repeat(learner):
    user_id, _ = learner

    with SessionLocal.begin() as db:
        topics = list(db.scalars(
            select(LearningTopic)
            .where(
                LearningTopic.slug.in_(list(LABS))
            )
        ))

        assert len(topics) == 6

        for topic in topics:
            for kind in ('theory', 'quiz', 'lab'):
                add_result(
                    db, user_id, topic.id, kind,
                )

        assert sync_rewards(db, user_id) == 1550

        add_result(
            db, user_id, topics[0].id, 'quiz',
        )

        add_result(
            db, user_id, topics[0].id, 'lab',
        )

        assert sync_rewards(db, user_id) == 0

    with SessionLocal() as db:
        data = get_progress(db, user_id)

        assert data['percent'] == 100
        assert data['level']['number'] == 8

        assert all(
            item['earned_at'] is not None
            for item in data['achievements']
        )

        assert len(data['events']) == 25


def test_progress_requires_login():
    with TestClient(app) as client:
        response = client.get('/api/v1/progress')

        assert response.status_code == 401
