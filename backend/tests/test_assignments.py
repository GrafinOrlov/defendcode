import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, or_, select, text

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError('Используйте только defendcode_test')

from app.core.security import hash_session_token
from app.database import SessionLocal
from app.main import app
from app.models import (
    AuditLog, GroupAssignment, GroupMember, LabAttempt, LearningTopic,
    QuizAttempt, RateLimitBucket, Role, StudyGroup, TheoryCompletion,
    User, UserSession, XpEvent,
)
from app.schemas.assignments import AssignmentCreate
from app.schemas.auth import UserResponse
from app.seed_learning import seed_learning
from app.services.assignments import AssignmentService, assignment_status
from app.services.lab_content import LAB_VERSION


@pytest.fixture
def sample():
    records = {}

    with SessionLocal.begin() as db:
        seed_learning(db)
        db.execute(delete(RateLimitBucket))
        roles = dict(db.execute(select(Role.name, Role.id)).all())

        for name, role in (
            ('owner', 'teacher'),
            ('other', 'teacher'),
            ('admin', 'admin'),
            ('student', 'student'),
            ('second', 'student'),
            ('outsider', 'student'),
        ):
            user = User(
                email=f'{uuid4().hex}@example.com',
                full_name=name,
                password_hash='unused',
                role_id=roles[role],
            )

            db.add(user)
            db.flush()
            token = token_urlsafe(32)

            db.add(UserSession(
                user_id=user.id,
                token_hash=hash_session_token(token),
                expires_at=(
                    datetime.now(timezone.utc)
                    + timedelta(hours=1)
                ),
            ))

            records[name] = {
                'id': user.id,
                'token': token,
                'actor': UserResponse(
                    id=user.id,
                    email=user.email,
                    full_name=name,
                    role=role,
                    is_active=True,
                ),
            }

        group = StudyGroup(
            name='Assignment test',
            teacher_id=records['owner']['id'],
            invite_code=token_urlsafe(18),
        )

        db.add(group)
        db.flush()
        group_id = group.id

        for name in ('student', 'second'):
            db.add(GroupMember(
                group_id=group_id,
                user_id=records[name]['id'],
            ))

        topic_id = db.scalar(
            select(LearningTopic.id)
            .where(LearningTopic.slug == 'sql-injection')
        )

    try:
        with ExitStack() as stack:
            for record in records.values():
                client = stack.enter_context(TestClient(
                    app,
                    base_url='https://testserver',
                    headers={'X-DefendCode-Request': '1'},
                ))

                client.cookies.set(
                    'defendcode_session',
                    record['token'],
                )

                record['client'] = client

            yield records, group_id, topic_id

    finally:
        ids = [r['id'] for r in records.values()]

        with SessionLocal.begin() as db:
            db.execute(
                delete(StudyGroup)
                .where(StudyGroup.teacher_id.in_(ids))
            )

            db.execute(delete(AuditLog).where(
                or_(
                    AuditLog.actor_id.in_(ids),
                    AuditLog.target_user_id.in_(ids),
                )
            ))

            db.execute(delete(User).where(User.id.in_(ids)))


def base(group):
    return f'/api/v1/groups/{group}/assignments'


def create(sample, kind='quiz'):
    people, group, topic = sample
    client = people['owner']['client']

    response = client.post(
        base(group),
        json={'topic_id': topic, 'kind': kind},
    )

    assert response.status_code == 201, response.text

    return client.get(base(group)).json()['items'][0]['id']


@pytest.mark.parametrize('completed,due,cancelled,expected', [
    (None, None, False, 'pending'),
    (None, 1, False, 'pending'),
    (None, -1, False, 'overdue'),
    (-2, -1, False, 'done'),
    (-1, -1, False, 'done'),
    (0, -1, False, 'late'),
    (None, -1, True, 'cancelled'),
])
def test_status_boundaries(completed, due, cancelled, expected):
    now = datetime.now(timezone.utc)

    def stamp(n):
        return None if n is None else now + timedelta(hours=n)

    assert assignment_status(
        stamp(completed),
        stamp(due),
        now if cancelled else None,
        now,
    ) == expected


def test_create_and_student_visibility(sample):
    people, group, _ = sample
    task_id = create(sample)

    response = people['student']['client'].get(base(group))

    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'

    data = response.json()

    assert not data['can_manage']
    assert data['topics'] == []
    assert data['items'][0]['id'] == task_id
    assert data['items'][0]['status'] == 'pending'


@pytest.mark.parametrize('who,status', [
    ('other', 404),
    ('admin', 404),
    ('outsider', 404),
])
def test_group_access(sample, who, status):
    people, group, _ = sample

    assert people[who]['client'].get(
        base(group)
    ).status_code == status


def test_student_cannot_assign_cancel_or_read_roster(sample):
    people, group, topic = sample
    task_id = create(sample)
    client = people['student']['client']

    assert client.post(
        base(group),
        json={'topic_id': topic, 'kind': 'theory'},
    ).status_code == 403

    assert client.post(
        f'{base(group)}/{task_id}/cancel'
    ).status_code == 403

    assert client.get(
        f'{base(group)}/{task_id}/results'
    ).status_code == 403


def test_duplicate_cancel_and_reassign(sample):
    people, group, topic = sample
    task_id = create(sample)
    client = people['owner']['client']

    assert client.post(
        base(group),
        json={'topic_id': topic, 'kind': 'quiz'},
    ).status_code == 409

    for _ in range(2):
        assert client.post(
            f'{base(group)}/{task_id}/cancel'
        ).status_code == 204

    assert create(sample) != task_id

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.actor_id == people['owner']['id'],
                AuditLog.action == 'assignment.cancelled',
            )
        ) == 1


def test_validation(sample):
    people, group, topic = sample
    future = datetime.now(timezone.utc) + timedelta(days=1)

    for extra in (
        {'due_at': future.replace(tzinfo=None).isoformat()},
        {'due_at': (future - timedelta(days=2)).isoformat()},
        {'topic_id': True},
        {'kind': 'exam'},
        {'creator_id': 123},
        {'note': 'x' * 1001},
    ):
        response = people['owner']['client'].post(
            base(group),
            json={
                'topic_id': topic,
                'kind': 'quiz',
                **extra,
            },
        )

        assert response.status_code == 422, response.text


def test_prior_success_and_earliest_time_no_new_xp(sample):
    people, group, topic = sample
    task_id = create(sample)
    student_id = people['student']['id']
    now = datetime.now(timezone.utc)

    with SessionLocal.begin() as db:
        db.get(
            GroupAssignment,
            task_id,
        ).due_at = now - timedelta(hours=1)

        for passed, hours in (
            (False, -4),
            (True, -3),
            (True, 0),
        ):
            db.add(QuizAttempt(
                user_id=student_id,
                topic_id=topic,
                score=100 if passed else 0,
                correct_answers=3 if passed else 0,
                total_questions=3,
                passed=passed,
                feedback=[],
                created_at=now + timedelta(hours=hours),
            ))

    for _ in range(2):
        item = people['student']['client'].get(
            base(group)
        ).json()['items'][0]

        assert item['status'] == 'done'

        response = people['owner']['client'].get(
            f'{base(group)}/{task_id}/results'
        )

        roster = response.json()['items']

        assert next(
            x for x in roster if x['id'] == student_id
        )['status'] == 'done'

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count())
            .select_from(XpEvent)
            .where(XpEvent.user_id == student_id)
        ) == 0


def test_lab_version_and_late_result(sample):
    people, group, topic = sample
    task_id = create(sample, 'lab')
    now = datetime.now(timezone.utc)

    with SessionLocal.begin() as db:
        db.get(
            GroupAssignment,
            task_id,
        ).due_at = now - timedelta(hours=1)

        db.add(LabAttempt(
            user_id=people['student']['id'],
            topic_id=topic,
            task_version=LAB_VERSION - 1,
            source='old',
            feedback=[],
            passed=True,
        ))

    assert people['student']['client'].get(
        base(group)
    ).json()['items'][0]['status'] == 'overdue'

    with SessionLocal.begin() as db:
        db.add(LabAttempt(
            user_id=people['student']['id'],
            topic_id=topic,
            task_version=LAB_VERSION,
            source='current',
            feedback=[],
            passed=True,
        ))

    assert people['student']['client'].get(
        base(group)
    ).json()['items'][0]['status'] == 'late'


def test_membership_exit_preserves_result(sample):
    people, group, topic = sample
    task_id = create(sample, 'theory')
    student_id = people['student']['id']

    with SessionLocal.begin() as db:
        db.add(TheoryCompletion(
            user_id=student_id,
            topic_id=topic,
        ))

        db.execute(delete(GroupMember).where(
            GroupMember.group_id == group,
            GroupMember.user_id == student_id,
        ))

    assert people['student']['client'].get(
        base(group)
    ).status_code == 404

    roster = people['owner']['client'].get(
        f'{base(group)}/{task_id}/results'
    ).json()

    assert roster['total'] == 1

    with SessionLocal() as db:
        assert db.get(
            TheoryCompletion,
            (student_id, topic),
        ) is not None


def test_roster_pagination_and_assignment_scope(sample):
    people, group, _ = sample
    task_id = create(sample)
    client = people['owner']['client']

    pages = [
        client.get(
            f'{base(group)}/{task_id}/results?limit=1&offset={i}'
        ).json()
        for i in (0, 1)
    ]

    assert all(p['total'] == 2 for p in pages)

    assert (
        pages[0]['items'][0]['id']
        != pages[1]['items'][0]['id']
    )

    with SessionLocal.begin() as db:
        other = StudyGroup(
            name='Second',
            teacher_id=people['owner']['id'],
            invite_code=token_urlsafe(18),
        )

        db.add(other)
        db.flush()
        other_id = other.id

    assert client.get(
        f'{base(other_id)}/{task_id}/results'
    ).status_code == 404

    assert client.post(
        f'{base(other_id)}/{task_id}/cancel'
    ).status_code == 404


def test_authentication_header_and_pagination(sample):
    people, group, topic = sample

    with TestClient(app) as guest:
        assert guest.get(base(group)).status_code == 401

    client = people['owner']['client']

    assert client.post(
        base(group),
        headers={'X-DefendCode-Request': ''},
        json={'topic_id': topic, 'kind': 'quiz'},
    ).status_code == 403

    for query in ('limit=0', 'limit=101', 'offset=-1'):
        assert client.get(
            f'{base(group)}?{query}'
        ).status_code == 422


def test_parallel_creation_produces_one_active_assignment(sample):
    people, group, topic = sample
    barrier = Barrier(2)

    def create_one(_):
        with SessionLocal() as db:
            db.execute(
                text("SET LOCAL lock_timeout = '5s'")
            )

            barrier.wait(timeout=10)

            try:
                AssignmentService(
                    db,
                    people['owner']['actor'],
                ).create(
                    group,
                    AssignmentCreate(
                        topic_id=topic,
                        kind='quiz',
                    ),
                )

                return 201

            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            pool.map(create_one, range(2))
        ) == [201, 409]

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count())
            .select_from(GroupAssignment)
            .where(
                GroupAssignment.group_id == group,
                GroupAssignment.cancelled_at.is_(None),
            )
        ) == 1


def test_archive_lists_and_keeps_record(sample):
    people, group, _ = sample
    cancelled_id = create(sample, 'quiz')
    active_id = create(sample, 'theory')
    owner = people['owner']['client']

    assert owner.post(
        f'{base(group)}/{cancelled_id}/cancel'
    ).status_code == 204

    active = owner.get(base(group)).json()
    archive = owner.get(
        base(group),
        params={'view': 'cancelled'},
    ).json()

    assert active['total'] == 1
    assert active['items'][0]['id'] == active_id

    assert archive['total'] == 1
    assert archive['items'][0]['id'] == cancelled_id
    assert archive['items'][0]['cancelled_at'] is not None

    student = people['student']['client'].get(
        base(group)
    ).json()

    assert student['total'] == 1
    assert student['items'][0]['id'] == active_id

    with SessionLocal() as db:
        record = db.get(GroupAssignment, cancelled_id)
        assert record is not None
        assert record.cancelled_at is not None


def test_archive_pagination_counts_filtered_rows(sample):
    people, group, _ = sample

    ids = [
        create(sample, kind)
        for kind in ('quiz', 'theory', 'lab')
    ]

    owner = people['owner']['client']

    for task_id in ids[1:]:
        assert owner.post(
            f'{base(group)}/{task_id}/cancel'
        ).status_code == 204

    active = owner.get(
        base(group),
        params={'limit': 1, 'offset': 0},
    ).json()

    assert active['total'] == 1
    assert active['items'][0]['id'] == ids[0]

    pages = [
        owner.get(
            base(group),
            params={
                'view': 'cancelled',
                'limit': 1,
                'offset': offset,
            },
        ).json()
        for offset in (0, 1)
    ]

    assert all(page['total'] == 2 for page in pages)

    assert {
        page['items'][0]['id']
        for page in pages
    } == set(ids[1:])


def test_archive_restricted_to_owner(sample):
    people, group, _ = sample

    for who, status in (
        ('student', 403),
        ('other', 404),
        ('admin', 404),
        ('outsider', 404),
    ):
        response = people[who]['client'].get(
            base(group),
            params={'view': 'cancelled'},
        )

        assert response.status_code == status


def test_archive_unknown_view_rejected(sample):
    people, group, _ = sample

    for value in ('all', 'removed', 'unknown'):
        response = people['owner']['client'].get(
            base(group),
            params={'view': value},
        )

        assert response.status_code == 422

