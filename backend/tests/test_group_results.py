import os
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError('Тесты разрешены только в defendcode_test')

from app.core.security import hash_session_token
from app.database import SessionLocal
from app.main import app
from app.models import (
    GroupMember, LabAttempt, LearningTopic, QuizAttempt, Role,
    StudyGroup, TheoryCompletion, User, UserSession, XpEvent,
)
from app.seed_learning import seed_learning
from app.services.lab_content import LABS, LAB_VERSION


@pytest.fixture
def sample():
    records = {}

    with SessionLocal.begin() as db:
        seed_learning(db)
        roles = dict(db.execute(select(Role.name, Role.id)).all())

        for key, role in (
            ('teacher', 'teacher'),
            ('other', 'teacher'),
            ('admin', 'admin'),
            ('student', 'student'),
            ('second', 'student'),
            ('outsider', 'student'),
        ):
            user = User(
                email=f'{uuid4().hex}@example.com',
                full_name=key,
                password_hash='unused',
                role_id=roles[role],
            )

            db.add(user)
            db.flush()

            token = token_urlsafe(32)

            db.add(UserSession(
                user_id=user.id,
                token_hash=hash_session_token(token),
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            ))

            records[key] = {
                'id': user.id,
                'token': token,
            }

        group = StudyGroup(
            name='Результаты: тест',
            teacher_id=records['teacher']['id'],
            invite_code=token_urlsafe(18),
        )

        db.add(group)
        db.flush()
        group_id = group.id

        for key in ('student', 'second'):
            db.add(GroupMember(
                group_id=group_id,
                user_id=records[key]['id'],
            ))

        topics = list(db.scalars(
            select(LearningTopic.id)
            .where(LearningTopic.slug.in_(list(LABS)))
            .order_by(LearningTopic.position)
        ))

    try:
        with ExitStack() as stack:
            for record in records.values():
                client = stack.enter_context(
                    TestClient(app, base_url='https://testserver')
                )

                client.cookies.set(
                    'defendcode_session',
                    record['token'],
                )

                record['client'] = client

            yield records, group_id, topics

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(StudyGroup)
                .where(StudyGroup.id == group_id)
            )

            db.execute(
                delete(User).where(
                    User.id.in_([r['id'] for r in records.values()])
                )
            )


def add_results(db, user_id, topic_id):
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)

    db.add(TheoryCompletion(
        user_id=user_id,
        topic_id=topic_id,
        completed_at=old,
    ))

    for passed in (True, True, False):
        db.add(QuizAttempt(
            user_id=user_id,
            topic_id=topic_id,
            score=100 if passed else 0,
            correct_answers=3 if passed else 0,
            total_questions=3,
            passed=passed,
            feedback=[],
            created_at=old,
        ))

        db.add(LabAttempt(
            user_id=user_id,
            topic_id=topic_id,
            task_version=LAB_VERSION,
            source='private test code',
            passed=passed,
            feedback=[],
            created_at=old,
        ))

    for kind, points in (
        ('theory', 25),
        ('quiz', 50),
        ('lab', 100),
        ('topic', 50),
    ):
        db.add(XpEvent(
            user_id=user_id,
            event_key=f'{kind}:{topic_id}',
            points=points,
            title='fixture',
        ))


def url(group_id):
    return f'/api/v1/groups/{group_id}/results'


def test_empty_group(sample):
    records, group_id, _ = sample

    with SessionLocal.begin() as db:
        db.execute(
            delete(GroupMember)
            .where(GroupMember.group_id == group_id)
        )

    data = records['teacher']['client'].get(url(group_id)).json()

    assert data['total'] == 0 and data['items'] == []
    assert data['average_percent'] == 0
    assert data['finished_students'] == 0


def test_repeated_attempts_and_history_before_joining(sample):
    records, group_id, topics = sample

    with SessionLocal.begin() as db:
        add_results(db, records['student']['id'], topics[0])

    response = records['teacher']['client'].get(url(group_id))

    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'

    data = response.json()

    assert data['total'] == 2
    assert data['average_percent'] == 8.3

    first = next(
        s for s in data['items']
        if s['id'] == records['student']['id']
    )

    assert first['completed_steps'] == 3
    assert first['percent'] == 16
    assert first['xp'] == 225

    second = next(
        s for s in data['items']
        if s['id'] == records['second']['id']
    )

    assert second['completed_steps'] == 0
    assert second['xp'] == 0


def test_pagination_keeps_whole_group_statistics(sample):
    records, group_id, topics = sample

    with SessionLocal.begin() as db:
        add_results(db, records['student']['id'], topics[0])

    pages = [
        records['teacher']['client'].get(
            url(group_id),
            params={'limit': 1, 'offset': offset},
        ).json()
        for offset in (0, 1)
    ]

    assert pages[0]['items'][0]['id'] != pages[1]['items'][0]['id']

    assert all(
        p['total'] == 2 and p['average_percent'] == 8.3
        for p in pages
    )


def test_details_do_not_expose_answers_or_source(sample):
    records, group_id, topics = sample

    with SessionLocal.begin() as db:
        add_results(db, records['student']['id'], topics[0])

    response = records['teacher']['client'].get(
        f'{url(group_id)}/{records["student"]["id"]}'
    )

    assert response.status_code == 200

    data = response.json()
    assert len(data['topics']) == 6

    item = data['topics'][0]

    assert item['theory_completed']
    assert item['quiz_passed']
    assert item['lab_passed']
    assert item['best_score'] == 100
    assert item['quiz_attempts'] == 3
    assert item['lab_attempts'] == 3

    for forbidden in (
        'password', 'password_hash',
        'feedback', 'source', 'reference',
    ):
        assert f'"{forbidden}":' not in response.text

    assert 'private test code' not in response.text


def test_old_lab_version_not_counted(sample):
    records, group_id, topics = sample

    with SessionLocal.begin() as db:
        db.add(LabAttempt(
            user_id=records['student']['id'],
            topic_id=topics[0],
            task_version=LAB_VERSION - 1,
            source='old',
            passed=True,
            feedback=[],
        ))

    client = records['teacher']['client']

    data = client.get(
        f'{url(group_id)}/{records["student"]["id"]}'
    ).json()

    assert not data['topics'][0]['lab_passed']
    assert data['topics'][0]['lab_attempts'] == 0
    assert client.get(url(group_id)).json()['average_percent'] == 0


def test_completed_course(sample):
    records, group_id, topics = sample

    with SessionLocal.begin() as db:
        for topic_id in topics:
            add_results(db, records['student']['id'], topic_id)

    data = records['teacher']['client'].get(url(group_id)).json()

    assert data['finished_students'] == 1
    assert data['average_percent'] == 50
    assert max(s['completed_steps'] for s in data['items']) == 18


@pytest.mark.parametrize(
    'who,status',
    [('student', 403), ('other', 404), ('admin', 404)],
)
def test_only_group_owner_can_read(sample, who, status):
    records, group_id, _ = sample
    client = records[who]['client']

    assert client.get(url(group_id)).status_code == status

    assert client.get(
        f'{url(group_id)}/{records["student"]["id"]}'
    ).status_code == status


def test_nonmember_details_not_available(sample):
    records, group_id, _ = sample

    response = records['teacher']['client'].get(
        f'{url(group_id)}/{records["outsider"]["id"]}',
    )

    assert response.status_code == 404


def test_leaving_revokes_access_not_progress(sample):
    records, group_id, topics = sample
    student_id = records['student']['id']

    with SessionLocal.begin() as db:
        add_results(db, student_id, topics[0])

        db.execute(delete(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.user_id == student_id,
        ))

    client = records['teacher']['client']

    assert client.get(
        f'{url(group_id)}/{student_id}'
    ).status_code == 404

    assert client.get(url(group_id)).json()['total'] == 1

    with SessionLocal() as db:
        assert db.get(
            TheoryCompletion,
            (student_id, topics[0]),
        ) is not None

        assert db.scalar(
            select(func.sum(XpEvent.points))
            .where(XpEvent.user_id == student_id)
        ) == 225


def test_guest_cannot_read(sample):
    records, group_id, _ = sample

    with TestClient(app) as client:
        assert client.get(url(group_id)).status_code == 401

        assert client.get(
            f'{url(group_id)}/{records["student"]["id"]}'
        ).status_code == 401


def test_invalid_pagination(sample):
    records, group_id, _ = sample
    client = records['teacher']['client']

    for params in (
        {'limit': 0},
        {'limit': 101},
        {'offset': -1},
    ):
        assert client.get(
            url(group_id),
            params=params,
        ).status_code == 422


def test_view_does_not_award_xp(sample):
    records, group_id, topics = sample
    student_id = records['student']['id']

    with SessionLocal.begin() as db:
        db.add(TheoryCompletion(
            user_id=student_id,
            topic_id=topics[0],
        ))

    client = records['teacher']['client']

    for _ in range(2):
        assert client.get(url(group_id)).status_code == 200

        assert client.get(
            f'{url(group_id)}/{student_id}'
        ).status_code == 200

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count())
            .select_from(XpEvent)
            .where(XpEvent.user_id == student_id)
        ) == 0
