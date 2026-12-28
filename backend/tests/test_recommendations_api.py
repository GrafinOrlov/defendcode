import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError('Тесты допускаются только в defendcode_test')

from app.database import SessionLocal
from app.main import app
from app.models import (
    LabAttempt, LearningTopic, QuizAttempt, Role,
    TheoryCompletion, User,
)
from app.routers.recommendations import (
    latest_attempts, recommendations_for_user,
)
from app.seed_learning import seed_learning
from app.services.lab_content import LAB_VERSION


@pytest.fixture
def people():
    with SessionLocal.begin() as db:
        seed_learning(db)
        role_id = db.scalar(
            select(Role.id).where(Role.name == 'student')
        )

        users = [User(
            email=f'{uuid4().hex}@example.com',
            full_name='Recommendations Test',
            password_hash='unused',
            role_id=role_id,
        ) for _ in range(2)]

        db.add_all(users)
        db.flush()

        ids = [user.id for user in users]

        topic_id = db.scalar(
            select(LearningTopic.id).where(
                LearningTopic.slug == 'sql-injection'
            )
        )

    yield ids, topic_id

    with SessionLocal.begin() as db:
        db.execute(
            delete(User).where(User.id.in_(ids))
        )


def test_user_isolation_and_current_lab_version(people):
    ids, topic_id = people

    feedback = [
        {'group': 'functional', 'passed': True},
        {'group': 'security', 'passed': False},
    ]

    with SessionLocal.begin() as db:
        for user_id in ids:
            db.add(TheoryCompletion(
                user_id=user_id,
                topic_id=topic_id,
            ))

            db.add(QuizAttempt(
                user_id=user_id,
                topic_id=topic_id,
                score=100,
                correct_answers=3,
                total_questions=3,
                passed=True,
                feedback=[],
            ))

            db.add(LabAttempt(
                user_id=user_id,
                topic_id=topic_id,
                task_version=LAB_VERSION,
                source='fixture',
                passed=user_id == ids[1],
                feedback=[
                    dict(item, passed=True)
                    for item in feedback
                ] if user_id == ids[1] else feedback,
            ))

        db.add(LabAttempt(
            user_id=ids[0],
            topic_id=topic_id,
            task_version=LAB_VERSION - 1,
            source='old fixture',
            passed=True,
            feedback=[],
        ))

    with SessionLocal() as db:
        first = recommendations_for_user(db, ids[0])
        second = recommendations_for_user(db, ids[1])

    item = next(
        t for t in first['items']
        if t['slug'] == 'sql-injection'
    )

    assert item['next_action'] == 'lab'
    assert item['lab_passed'] is False
    assert item['error_points'] == 15

    assert all(
        t['slug'] != 'sql-injection'
        for t in second['items']
    )

    assert second['completed_topics'] == 1


def test_latest_attempt_is_selected_by_time(people):
    ids, topic_id = people
    now = datetime.now(timezone.utc)

    with SessionLocal.begin() as db:
        newer = QuizAttempt(
            user_id=ids[0],
            topic_id=topic_id,
            score=100,
            correct_answers=3,
            total_questions=3,
            passed=True,
            feedback=[],
            created_at=now,
        )

        db.add(newer)
        db.flush()
        expected_id = newer.id

        db.add(QuizAttempt(
            user_id=ids[0],
            topic_id=topic_id,
            score=0,
            correct_answers=0,
            total_questions=3,
            passed=False,
            feedback=[],
            created_at=now - timedelta(minutes=5),
        ))

    with SessionLocal() as db:
        found = latest_attempts(
            db, QuizAttempt, ids[0],
        )

        assert found[topic_id].id == expected_id


def test_recommendations_require_session():
    with TestClient(app) as client:
        response = client.get(
            '/api/v1/recommendations'
        )

        assert response.status_code == 401
