import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, or_, select, text

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError(
        'Тесты допускаются только в defendcode_test'
    )

from app.core.security import hash_password
from app.database import SessionLocal
from app.main import app
from app.models import (
    AuditLog,
    GroupMember,
    LearningTopic,
    RateLimitBucket,
    Role,
    StudyGroup,
    TheoryCompletion,
    User,
    XpEvent,
)
from app.schemas.auth import UserResponse
from app.services.groups import GroupService


BASE = '/api/v1/groups'
PASSWORD = 'GroupsTestPassword2026!'


@pytest.fixture
def people():
    records = {}

    with SessionLocal.begin() as db:
        db.execute(delete(RateLimitBucket))

        roles = dict(
            db.execute(
                select(Role.name, Role.id)
            ).all()
        )

        password_hash = hash_password(PASSWORD)

        for key, role in (
            ('teacher', 'teacher'),
            ('other', 'teacher'),
            ('student', 'student'),
            ('second', 'student'),
            ('admin', 'admin'),
        ):
            user = User(
                email=f'{uuid4().hex}@example.com',
                full_name=key,
                password_hash=password_hash,
                role_id=roles[role],
            )

            db.add(user)
            db.flush()

            records[key] = {
                'id': user.id,
                'email': user.email,
            }

    ids = [
        record['id']
        for record in records.values()
    ]

    try:
        with ExitStack() as stack:
            for record in records.values():
                client = stack.enter_context(
                    TestClient(
                        app,
                        base_url='https://testserver',
                        headers={
                            'X-DefendCode-Request': '1',
                        },
                    )
                )

                response = client.post(
                    '/api/v1/auth/login',
                    json={
                        'email': record['email'],
                        'password': PASSWORD,
                    },
                )

                assert response.status_code == 200

                record['client'] = client
                record['user'] = UserResponse.model_validate(
                    response.json()
                )

            yield records

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(StudyGroup)
                .where(StudyGroup.teacher_id.in_(ids))
            )

            db.execute(
                delete(AuditLog).where(
                    or_(
                        AuditLog.actor_id.in_(ids),
                        AuditLog.target_user_id.in_(ids),
                    )
                )
            )

            db.execute(
                delete(User)
                .where(User.id.in_(ids))
            )


def create(people, owner='teacher'):
    response = people[owner]['client'].post(
        BASE,
        json={'name': '  Учебная   группа  '},
    )

    assert response.status_code == 201
    assert response.json()['name'] == 'Учебная группа'

    return response.json()


def join(people, group, who='student'):
    return people[who]['client'].post(
        f'{BASE}/join',
        json={'code': group['invite_code']},
    )


@pytest.mark.parametrize('owner', ['teacher', 'admin'])
def test_create_and_list_own_groups(people, owner):
    group = create(people, owner)

    assert len(group['invite_code']) == 24

    result = people[owner]['client'].get(BASE).json()

    assert result['total'] == 1
    assert result['items'][0]['id'] == group['id']


def test_student_cannot_create_or_read_roster(people):
    group = create(people)
    student = people['student']['client']

    assert student.post(
        BASE,
        json={'name': 'Группа'},
    ).status_code == 403

    assert join(people, group).status_code == 200

    assert student.get(
        f'{BASE}/{group["id"]}/members'
    ).status_code == 403

    assert student.post(
        f'{BASE}/{group["id"]}/invite'
    ).status_code == 403


def test_repeat_join_and_private_code(people):
    group = create(people)

    assert join(people, group).json()['joined'] is True
    assert join(people, group).json()['joined'] is False

    item = people['student']['client'].get(
        BASE
    ).json()['items'][0]

    assert item['invite_code'] is None
    assert item['can_manage'] is False
    assert item['member_count'] == 1

    roster = people['teacher']['client'].get(
        f'{BASE}/{group["id"]}/members'
    ).json()

    assert roster['total'] == 1

    assert set(roster['items'][0]) == {
        'id',
        'full_name',
        'email',
        'joined_at',
    }


def test_other_teacher_and_admin_cannot_manage_group(people):
    group = create(people)

    for who in ('other', 'admin'):
        client = people[who]['client']

        assert client.get(BASE).json()['total'] == 0

        assert client.get(
            f'{BASE}/{group["id"]}/members'
        ).status_code == 404

        assert client.post(
            f'{BASE}/{group["id"]}/invite'
        ).status_code == 404


def test_rotation_does_not_remove_members(people):
    group = create(people)

    assert join(people, group).status_code == 200

    response = people['teacher']['client'].post(
        f'{BASE}/{group["id"]}/invite'
    )

    assert response.status_code == 200

    assert (
        response.json()['invite_code']
        != group['invite_code']
    )

    assert join(
        people,
        group,
        'second',
    ).status_code == 404

    group['invite_code'] = response.json()['invite_code']

    assert join(
        people,
        group,
        'second',
    ).status_code == 200

    assert people['student']['client'].get(
        BASE
    ).json()['total'] == 1


def test_join_and_leave_preserve_learning_and_xp(people):
    user_id = people['student']['id']

    with SessionLocal.begin() as db:
        topic = LearningTopic(
            slug=f'group-probe-{uuid4().hex}',
            title='Проверка сохранности',
            summary='test',
            theory='test',
            cwe_id=89,
            position=10000,
        )

        db.add(topic)
        db.flush()
        topic_id = topic.id

        db.add(TheoryCompletion(
            user_id=user_id,
            topic_id=topic_id,
        ))

        db.add(XpEvent(
            user_id=user_id,
            event_key=f'theory:{topic_id}',
            points=25,
            title='test',
        ))

    try:
        group = create(people)

        assert join(people, group).status_code == 200

        client = people['student']['client']

        for _ in range(2):
            assert client.delete(
                f'{BASE}/{group["id"]}/membership'
            ).status_code == 204

        assert client.get(BASE).json()['total'] == 0

        with SessionLocal() as db:
            assert db.get(
                TheoryCompletion,
                (user_id, topic_id),
            ) is not None

            assert db.get(
                XpEvent,
                (user_id, f'theory:{topic_id}'),
            ).points == 25

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(LearningTopic)
                .where(LearningTopic.id == topic_id)
            )


def test_owner_is_set_by_server_and_empty_name_rejected(people):
    client = people['teacher']['client']

    assert client.post(
        BASE,
        json={
            'name': 'Группа',
            'teacher_id': people['other']['id'],
        },
    ).status_code == 422

    assert client.post(
        BASE,
        json={'name': '  '},
    ).status_code == 422


def test_pagination_and_audit_without_invite_code(people):
    first = create(people)
    create(people)

    client = people['teacher']['client']

    pages = [
        client.get(
            BASE,
            params={'limit': 1, 'offset': i},
        ).json()
        for i in (0, 1)
    ]

    assert all(page['total'] == 2 for page in pages)

    assert (
        pages[0]['items'][0]['id']
        != pages[1]['items'][0]['id']
    )

    with SessionLocal() as db:
        event = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.actor_id == people['teacher']['id'],
                AuditLog.action == 'group.created',
            )
            .order_by(AuditLog.id)
        )

        assert event.new_value == {
            'group_id': first['id'],
        }


def test_blocked_teacher_group_cannot_be_joined(people):
    group = create(people)

    with SessionLocal.begin() as db:
        db.get(
            User,
            people['teacher']['id'],
        ).is_active = False

    assert join(people, group).status_code == 404


def test_invalid_codes_are_rate_limited(people):
    client = people['student']['client']

    for _ in range(10):
        assert client.post(
            f'{BASE}/join',
            json={'code': 'z' * 24},
        ).status_code == 404

    response = client.post(
        f'{BASE}/join',
        json={'code': 'z' * 24},
    )

    assert response.status_code == 429
    assert response.headers['Retry-After'] == '60'


def test_browser_header_required(people):
    response = people['teacher']['client'].post(
        BASE,
        json={'name': 'Группа'},
        headers={'X-DefendCode-Request': ''},
    )

    assert response.status_code == 403


def test_parallel_join_creates_one_membership(people):
    group = create(people)
    barrier = Barrier(2)
    actor = people['student']['user']

    def enter(_):
        with SessionLocal() as db:
            db.execute(
                text("SET LOCAL lock_timeout = '5s'")
            )

            barrier.wait(timeout=10)

            return GroupService(
                db,
                actor,
            ).join(group['invite_code'])['joined']

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            pool.map(enter, range(2))
        ) == [False, True]

    with SessionLocal() as db:
        count = db.scalar(
            select(func.count())
            .select_from(GroupMember)
            .where(GroupMember.group_id == group['id'])
        )

        assert count == 1


def test_guest_cannot_list_groups():
    with TestClient(app) as client:
        assert client.get(BASE).status_code == 401