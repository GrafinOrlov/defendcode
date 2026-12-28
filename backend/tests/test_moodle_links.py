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
from sqlalchemy import delete, func, select, text

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError('Используйте только defendcode_test')

from app.core.security import hash_session_token
from app.database import SessionLocal
from app.main import app
from app.models import (
    AuditLog, GroupMember, MoodleCourseLink, RateLimitBucket,
    Role, StudyGroup, User, UserSession,
)
from app.schemas.auth import UserResponse
from app.schemas.moodle_links import LinkSave
from app.services.moodle import MoodleCheck, MoodleClient, MoodleError
from app.services.moodle_links import MoodleLinkService


BASE = '/api/v1/integrations/moodle/group-links'
URL = 'https://moodle.example.test'
TOKEN = 't' * 32  # Не действующий токен.


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setenv('MOODLE_URL', URL)
    monkeypatch.setenv('MOODLE_TOKEN', TOKEN)
    calls = []

    def checked(self):
        calls.append(True)

        return MoodleCheck(
            checked_at=datetime.now(timezone.utc),
            site_name='Mock Moodle',
            release='test',
            service_user_id=3,
            courses=[
                dict(id=9, fullname='Первый курс', shortname='C1'),
                dict(id=10, fullname='Другой курс', shortname='C2'),
            ],
        )

    monkeypatch.setattr(MoodleClient, 'check', checked)
    people = {}

    with SessionLocal.begin() as db:
        db.execute(delete(RateLimitBucket))
        roles = dict(db.execute(select(Role.name, Role.id)).all())

        for role in ('admin', 'teacher', 'student'):
            user = User(
                email=f'{uuid4().hex}@example.com',
                full_name=role,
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

            people[role] = dict(
                id=user.id,
                token=token,
                actor=UserResponse(
                    id=user.id,
                    email=user.email,
                    full_name=role,
                    role=role,
                    is_active=True,
                ),
            )

        group = StudyGroup(
            name='Integration group',
            teacher_id=people['teacher']['id'],
            invite_code=token_urlsafe(18),
        )

        db.add(group)
        db.flush()
        group_id = group.id

        db.add(GroupMember(
            group_id=group_id,
            user_id=people['student']['id'],
        ))

    try:
        with ExitStack() as stack:
            for person in people.values():
                client = stack.enter_context(TestClient(
                    app,
                    base_url='https://testserver',
                    headers={'X-DefendCode-Request': '1'},
                ))

                client.cookies.set(
                    'defendcode_session',
                    person['token'],
                )

                person['client'] = client

            yield people, group_id, calls

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(StudyGroup)
                .where(StudyGroup.id == group_id)
            )

            db.execute(
                delete(AuditLog).where(
                    AuditLog.actor_id == people['admin']['id'],
                )
            )

            db.execute(
                delete(User).where(User.id.in_([
                    person['id']
                    for person in people.values()
                ]))
            )


def payload(revision=None, course=9):
    return dict(
        course_id=course,
        moodle_url=URL,
        expected_revision=revision,
    )


def link_for(client, group_id):
    response = client.get(BASE)
    assert response.status_code == 200

    return next(
        row['link']
        for row in response.json()['items']
        if row['id'] == group_id
    )


def test_admin_lists_group_metadata_not_roster(sample):
    people, group_id, calls = sample
    response = people['admin']['client'].get(BASE)

    row = next(
        row
        for row in response.json()['items']
        if row['id'] == group_id
    )

    assert set(row) == {'id', 'name', 'owner_name', 'link'}
    assert row['link'] is None
    assert 'invite_code' not in response.text
    assert TOKEN not in response.text
    assert response.headers['Cache-Control'] == 'no-store'
    assert calls == []


@pytest.mark.parametrize('role', ['teacher', 'student'])
def test_non_admin_denied(sample, role):
    people, group_id, calls = sample
    client = people[role]['client']

    assert client.get(BASE).status_code == 403

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
    ).status_code == 403

    assert client.post(
        f'{BASE}/{group_id}/remove',
        json={'expected_revision': 'a' * 32},
    ).status_code == 403

    assert calls == []


def test_guest_denied():
    with TestClient(app) as guest:
        assert guest.get(BASE).status_code == 401


def test_save_recheck_change_and_remove(sample):
    people, group_id, calls = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
    ).status_code == 204

    first = link_for(client, group_id)

    assert first['course_id'] == 9
    assert first['matches_configuration']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(first['revision'], 10),
    ).status_code == 204

    second = link_for(client, group_id)

    assert second['course_id'] == 10
    assert first['revision'] != second['revision']
    assert len(calls) == 2

    assert client.post(
        f'{BASE}/{group_id}/remove',
        json={'expected_revision': second['revision']},
    ).status_code == 204

    assert link_for(client, group_id) is None

    with SessionLocal() as db:
        assert db.get(
            GroupMember,
            (group_id, people['student']['id']),
        ) is not None

        events = db.scalars(
            select(AuditLog).where(
                AuditLog.actor_id == people['admin']['id'],
            )
        ).all()

        assert len(events) == 3
        assert TOKEN not in str([e.new_value for e in events])


def test_stale_tab_cannot_overwrite_or_remove(sample):
    people, group_id, _ = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
    ).status_code == 204

    original = link_for(client, group_id)

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(course=10),
    ).status_code == 409

    assert client.post(
        f'{BASE}/{group_id}/remove',
        json={'expected_revision': 'f' * 32},
    ).status_code == 409

    assert (
        link_for(client, group_id)['revision']
        == original['revision']
    )


def test_course_must_be_returned_by_moodle(sample):
    people, group_id, _ = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(course=999),
    ).status_code == 422

    assert link_for(client, group_id) is None


def test_remote_error_does_not_change_existing_link(
    sample,
    monkeypatch,
):
    people, group_id, _ = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
    ).status_code == 204

    previous = link_for(client, group_id)

    def fail(self):
        raise MoodleError(
            'timeout',
            'Истекло время ожидания.',
            504,
        )

    monkeypatch.setattr(MoodleClient, 'check', fail)

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(previous['revision'], 10),
    ).status_code == 504

    assert (
        link_for(client, group_id)['revision']
        == previous['revision']
    )


def test_changed_server_blocks_stale_selection(
    sample,
    monkeypatch,
):
    people, group_id, calls = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
    ).status_code == 204

    previous = link_for(client, group_id)

    monkeypatch.setenv(
        'MOODLE_URL',
        'https://different.example.test',
    )

    assert not link_for(
        client,
        group_id,
    )['matches_configuration']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(previous['revision']),
    ).status_code == 409

    assert len(calls) == 1


def test_unlink_works_without_moodle_configuration(
    sample,
    monkeypatch,
):
    people, group_id, calls = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
    ).status_code == 204

    previous = link_for(client, group_id)

    monkeypatch.delenv('MOODLE_URL')
    monkeypatch.delenv('MOODLE_TOKEN')

    assert client.post(
        f'{BASE}/{group_id}/remove',
        json={'expected_revision': previous['revision']},
    ).status_code == 204

    assert len(calls) == 1


@pytest.mark.parametrize('change', [
    {'course_id': True},
    {'course_id': 0},
    {'expected_revision': 'bad'},
    {'updated_by': 99},
])
def test_payload_validation(sample, change):
    people, group_id, calls = sample

    response = people['admin']['client'].put(
        f'{BASE}/{group_id}',
        json=payload() | change,
    )

    assert response.status_code == 422
    assert calls == []


def test_header_and_pagination_validation(sample):
    people, group_id, calls = sample
    client = people['admin']['client']

    assert client.put(
        f'{BASE}/{group_id}',
        json=payload(),
        headers={'X-DefendCode-Request': ''},
    ).status_code == 403

    for params in (
        {'limit': 0},
        {'limit': 51},
        {'offset': -1},
    ):
        assert client.get(
            BASE,
            params=params,
        ).status_code == 422

    assert calls == []


def test_parallel_admin_updates_do_not_overwrite(
    sample,
    monkeypatch,
):
    people, group_id, _ = sample
    barrier = Barrier(2)
    original_check = MoodleClient.check

    def check(self):
        result = original_check(self)
        barrier.wait(timeout=10)
        return result

    monkeypatch.setattr(MoodleClient, 'check', check)

    def save_one(course):
        with SessionLocal() as db:
            db.execute(
                text("SET LOCAL lock_timeout = '5s'")
            )

            try:
                MoodleLinkService(
                    db,
                    people['admin']['actor'],
                ).save(
                    group_id,
                    LinkSave(**payload(course=course)),
                )

                return 204

            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            pool.map(save_one, (9, 10))
        ) == [204, 409]

    with SessionLocal() as db:
        assert db.scalar(
            select(func.count())
            .select_from(MoodleCourseLink)
            .where(
                MoodleCourseLink.group_id == group_id,
            )
        ) == 1
