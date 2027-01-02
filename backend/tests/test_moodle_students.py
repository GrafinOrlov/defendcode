import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from threading import Barrier
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, text

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError('Используйте только defendcode_test')

from app.core.security import hash_session_token
from app.database import SessionLocal
from app.main import app
from app.models import (
    AuditLog, GroupMember, MoodleCourseLink, MoodleStudentLink,
    RateLimitBucket, Role, StudyGroup, User, UserSession,
)
from app.schemas.auth import UserResponse
from app.schemas.moodle_students import RemoteMember, StudentLinkSave
from app.services.moodle import FUNCTIONS, MoodleConfig, MoodleError
from app.services.moodle_students import RosterClient, StudentLinkService

URL = 'https://moodle.example.test'
TOKEN = 't' * 32  # Только тестовая строка.


def remote_client(raw, seen):
    def handler(request):
        assert not request.url.query
        fields = parse_qs(request.content.decode())
        seen.append(fields)
        fn = fields['wsfunction'][0]

        if fn == FUNCTIONS[0]:
            value = dict(
                sitename='Test',
                userid=3,
                functions=[{'name': x} for x in FUNCTIONS],
            )
        elif fn == FUNCTIONS[1]:
            value = [
                dict(id=9, fullname='Course', shortname='C')
            ]
        else:
            value = raw

        return httpx.Response(200, json=value)

    return RosterClient(
        MoodleConfig(URL, SecretStr(TOKEN)),
        httpx.MockTransport(handler),
    )


def test_roster_protocol_and_exclusion():
    seen = []
    result = remote_client([
        dict(id=3, fullname='Service'),
        dict(
            id=7,
            fullname='Student',
            email='not-needed@example.com',
        ),
    ], seen).members(9, 3)

    assert [
        x.model_dump() for x in result
    ] == [dict(id=7, fullname='Student')]

    options = {
        seen[-1][f'options[{i}][name]'][0]:
        seen[-1][f'options[{i}][value]'][0]
        for i in range(5)
    }

    assert options['onlyactive'] == '1'
    assert options['userfields'] == 'id,fullname'
    assert options['limitnumber'] == '501'


@pytest.mark.parametrize('raw', [
    {},
    [dict(id=True, fullname='Invalid')],
    [dict(id=7, fullname='A')] * 2,
    [dict(id=i + 1, fullname='A') for i in range(501)],
])
def test_invalid_remote_response(raw):
    with pytest.raises(MoodleError):
        remote_client(raw, []).members(9, 3)


def test_service_user_change_rejected():
    with pytest.raises(MoodleError):
        remote_client([], []).members(9, 99)


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setenv('MOODLE_URL', URL)
    monkeypatch.setenv('MOODLE_TOKEN', TOKEN)

    monkeypatch.setattr(
        RosterClient,
        'members',
        lambda *args: [
            RemoteMember(id=7, fullname='Student A'),
            RemoteMember(id=8, fullname='Student B'),
        ],
    )

    people = {}

    with SessionLocal.begin() as db:
        db.execute(delete(RateLimitBucket))
        roles = dict(
            db.execute(select(Role.name, Role.id)).all()
        )

        for name, role in [
            ('admin', 'admin'),
            ('teacher', 'teacher'),
            ('student', 'student'),
            ('second', 'student'),
            ('outsider', 'student'),
        ]:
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

            people[name] = dict(
                id=user.id,
                token=token,
                actor=UserResponse(
                    id=user.id,
                    email=user.email,
                    full_name=name,
                    role=role,
                    is_active=True,
                ),
            )

        group = StudyGroup(
            name='Mapping test',
            teacher_id=people['teacher']['id'],
            invite_code=token_urlsafe(18),
        )
        db.add(group)
        db.flush()

        gid, revision = group.id, uuid4().hex

        db.add(MoodleCourseLink(
            group_id=gid,
            moodle_url=URL,
            course_id=9,
            course_name='Course',
            course_shortname='C',
            service_user_id=3,
            revision=revision,
            checked_at=datetime.now(timezone.utc),
            updated_by=people['admin']['id'],
        ))

        for name in ('student', 'second'):
            db.add(GroupMember(
                group_id=gid,
                user_id=people[name]['id'],
            ))

    try:
        with ExitStack() as stack:
            for record in people.values():
                client = stack.enter_context(
                    TestClient(
                        app,
                        base_url='https://testserver',
                        headers={'X-DefendCode-Request': '1'},
                    )
                )

                client.cookies.set(
                    'defendcode_session',
                    record['token'],
                )
                record['client'] = client

            yield people, gid, revision

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(StudyGroup)
                .where(StudyGroup.id == gid)
            )
            db.execute(
                delete(AuditLog).where(
                    AuditLog.actor_id == people['admin']['id']
                )
            )
            db.execute(
                delete(User).where(
                    User.id.in_([
                        x['id'] for x in people.values()
                    ])
                )
            )


def base(gid):
    return (
        '/api/v1/integrations/moodle/group-links/'
        f'{gid}/students'
    )


def payload(revision, remote=7, expected=None):
    return dict(
        course_revision=revision,
        moodle_user_id=remote,
        expected_revision=expected,
    )


def mapping(sample):
    people, gid, _ = sample
    response = people['admin']['client'].get(base(gid))
    assert response.status_code == 200

    return next(
        x['link']
        for x in response.json()['items']
        if x['id'] == people['student']['id']
    )


def test_save_duplicate_stale_and_remove(sample):
    people, gid, revision = sample
    client = people['admin']['client']
    path = f'{base(gid)}/{people["student"]["id"]}'

    assert client.put(
        path, json=payload(revision)
    ).status_code == 204

    link = mapping(sample)
    assert link['moodle_user_id'] == 7 and link['current']

    assert client.put(
        path, json=payload(revision, 8)
    ).status_code == 409

    assert client.put(
        f'{base(gid)}/{people["second"]["id"]}',
        json=payload(revision),
    ).status_code == 409

    assert client.post(
        path + '/remove',
        json=dict(
            course_revision=revision,
            expected_revision=link['revision'],
        ),
    ).status_code == 204

    assert mapping(sample) is None

    with SessionLocal() as db:
        assert db.get(
            GroupMember,
            (gid, people['student']['id']),
        ) is not None

        events = db.scalars(
            select(AuditLog).where(
                AuditLog.actor_id == people['admin']['id']
            )
        ).all()

        assert {x.action for x in events} == {
            'moodle.student_linked',
            'moodle.student_unlinked',
        }


@pytest.mark.parametrize('role', ['teacher', 'student'])
def test_only_admin(sample, role):
    people, gid, revision = sample
    client = people[role]['client']

    assert client.get(base(gid)).status_code == 403

    assert client.post(
        base(gid) + '/candidates',
        json={'course_revision': revision},
    ).status_code == 403

    assert client.put(
        f'{base(gid)}/{people["student"]["id"]}',
        json=payload(revision),
    ).status_code == 403


def test_unknown_student_or_remote(sample):
    people, gid, revision = sample
    client = people['admin']['client']

    assert client.put(
        f'{base(gid)}/{people["outsider"]["id"]}',
        json=payload(revision),
    ).status_code == 404

    assert client.put(
        f'{base(gid)}/{people["student"]["id"]}',
        json=payload(revision, 999),
    ).status_code == 422

    assert mapping(sample) is None


def test_network_failure_and_stale_course(
    sample,
    monkeypatch,
):
    people, gid, revision = sample
    client = people['admin']['client']
    path = f'{base(gid)}/{people["student"]["id"]}'

    assert client.put(
        path, json=payload(revision)
    ).status_code == 204

    before = mapping(sample)

    def fail(*args):
        raise MoodleError('timeout', 'Timeout', 504)

    monkeypatch.setattr(RosterClient, 'members', fail)

    assert client.put(
        path,
        json=payload(revision, 8, before['revision']),
    ).status_code == 504

    assert mapping(sample)['revision'] == before['revision']

    with SessionLocal.begin() as db:
        db.get(MoodleCourseLink, gid).revision = uuid4().hex

    assert not mapping(sample)['current']

    assert client.put(
        path,
        json=payload(revision, 8, before['revision']),
    ).status_code == 409


@pytest.mark.parametrize(
    'table',
    [GroupMember, MoodleCourseLink],
)
def test_cascade_removes_mapping_only(sample, table):
    people, gid, revision = sample
    uid = people['student']['id']
    client = people['admin']['client']

    assert client.put(
        f'{base(gid)}/{uid}',
        json=payload(revision),
    ).status_code == 204

    with SessionLocal.begin() as db:
        query = delete(table).where(table.group_id == gid)
        if table is GroupMember:
            query = query.where(table.user_id == uid)
        db.execute(query)

    with SessionLocal() as db:
        assert db.get(
            MoodleStudentLink, (gid, uid)
        ) is None
        assert db.get(User, uid) is not None


def test_read_does_not_call_moodle_and_security_checks(
    sample,
    monkeypatch,
):
    people, gid, revision = sample

    def unexpected(*args):
        raise AssertionError(
            'GET не должен обращаться к Moodle'
        )

    monkeypatch.setattr(
        RosterClient, 'members', unexpected
    )

    client = people['admin']['client']
    response = client.get(base(gid))

    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'
    assert TOKEN not in response.text
    assert 'password_hash' not in response.text

    with TestClient(app) as guest:
        assert guest.get(base(gid)).status_code == 401

    assert client.post(
        base(gid) + '/candidates',
        headers={'X-DefendCode-Request': ''},
        json={'course_revision': revision},
    ).status_code == 403

    assert client.put(
        f'{base(gid)}/{people["student"]["id"]}',
        json=payload(revision, True),
    ).status_code == 422


def test_parallel_updates(sample, monkeypatch):
    people, gid, revision = sample
    barrier = Barrier(2)
    original = RosterClient.members

    def checked(*args):
        result = original(*args)
        barrier.wait(timeout=10)
        return result

    monkeypatch.setattr(RosterClient, 'members', checked)

    def save_one(remote):
        with SessionLocal() as db:
            db.execute(
                text("SET LOCAL lock_timeout = '5s'")
            )

            try:
                StudentLinkService(
                    db,
                    people['admin']['actor'],
                ).save(
                    gid,
                    people['student']['id'],
                    StudentLinkSave(
                        **payload(revision, remote)
                    ),
                )
                return 204

            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            pool.map(save_one, (7, 8))
        ) == [204, 409]
