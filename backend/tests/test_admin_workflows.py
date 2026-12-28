import os
from contextlib import ExitStack
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, or_, select

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError(
        'Тесты допускаются только в defendcode_test'
    )

from app.core.security import hash_password
from app.database import SessionLocal
from app.main import app
from app.models import (
    AuditLog,
    RateLimitBucket,
    Role,
    User,
)

PASSWORD = 'AdminWorkflowTest2026!'
BASE = '/api/v1/admin'


@pytest.fixture
def accounts():
    marker = uuid4().hex
    records = {}

    with SessionLocal.begin() as db:
        db.execute(delete(RateLimitBucket))

        roles = dict(
            db.execute(
                select(Role.name, Role.id)
            ).all()
        )

        password_hash = hash_password(PASSWORD)

        for name in ('admin', 'student', 'teacher'):
            user = User(
                email=f'{name}-{marker}@example.com',
                full_name=f'{marker} {name}',
                password_hash=password_hash,
                role_id=roles[name],
            )

            db.add(user)
            db.flush()

            records[name] = {
                'id': user.id,
                'email': user.email,
            }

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

            yield records, marker

    finally:
        ids = [
            record['id']
            for record in records.values()
        ]

        with SessionLocal.begin() as db:
            db.execute(
                delete(AuditLog).where(
                    or_(
                        AuditLog.actor_id.in_(ids),
                        AuditLog.target_user_id.in_(ids),
                    )
                )
            )

            db.execute(
                delete(User).where(User.id.in_(ids))
            )


def test_admin_filters_and_pagination(accounts):
    records, marker = accounts
    client = records['admin']['client']

    response = client.get(
        f'{BASE}/users',
        params={
            'search': marker,
            'role': 'student',
            'is_active': 'true',
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data['total'] == 1
    assert (
        data['items'][0]['id']
        == records['student']['id']
    )

    assert 'password_hash' not in data['items'][0]
    assert 'password' not in data['items'][0]

    pages = [
        client.get(
            f'{BASE}/users',
            params={
                'search': marker,
                'limit': 1,
                'offset': offset,
            },
        ).json()
        for offset in (0, 1)
    ]

    assert all(
        page['total'] == 3
        for page in pages
    )

    assert (
        pages[0]['items'][0]['id']
        != pages[1]['items'][0]['id']
    )


@pytest.mark.parametrize('role', ['student', 'teacher'])
def test_non_admin_cannot_manage_users(accounts, role):
    records, _ = accounts
    client = records[role]['client']
    target = records['student']['id']

    assert client.get(
        f'{BASE}/users'
    ).status_code == 403

    assert client.get(
        f'{BASE}/audit'
    ).status_code == 403

    assert client.patch(
        f'{BASE}/users/{target}/status',
        json={'is_active': False},
    ).status_code == 403

    assert client.patch(
        f'{BASE}/users/{target}/role',
        json={'role': 'admin'},
    ).status_code == 403


def test_role_change_revokes_session_and_records_actor(accounts):
    records, _ = accounts
    admin = records['admin']['client']
    student = records['student']

    response = admin.patch(
        f'{BASE}/users/{student["id"]}/role',
        json={'role': 'teacher'},
    )

    assert response.status_code == 200
    assert response.json()['role'] == 'teacher'

    assert student['client'].get(
        '/api/v1/auth/me'
    ).status_code == 401

    response = student['client'].post(
        '/api/v1/auth/login',
        json={
            'email': student['email'],
            'password': PASSWORD,
        },
    )

    assert response.status_code == 200
    assert response.json()['role'] == 'teacher'

    logs = admin.get(
        f'{BASE}/audit',
        params={
            'action': 'user.role_changed',
            'target_user_id': student['id'],
        },
    ).json()

    assert logs['total'] == 1

    assert (
        logs['items'][0]['actor_id']
        == records['admin']['id']
    )

    assert logs['items'][0]['source'] == 'database'

    assert (
        logs['items'][0]['old_value']
        != logs['items'][0]['new_value']
    )


def test_block_and_unblock_do_not_restore_old_session(accounts):
    records, _ = accounts
    admin = records['admin']['client']
    student = records['student']
    path = f'{BASE}/users/{student["id"]}/status'

    assert admin.patch(
        path,
        json={'is_active': False},
    ).status_code == 200

    assert student['client'].get(
        '/api/v1/auth/me'
    ).status_code == 401

    assert student['client'].post(
        '/api/v1/auth/login',
        json={
            'email': student['email'],
            'password': PASSWORD,
        },
    ).status_code == 401

    assert admin.patch(
        path,
        json={'is_active': True},
    ).status_code == 200

    assert student['client'].get(
        '/api/v1/auth/me'
    ).status_code == 401

    assert student['client'].post(
        '/api/v1/auth/login',
        json={
            'email': student['email'],
            'password': PASSWORD,
        },
    ).status_code == 200

    logs = admin.get(
        f'{BASE}/audit',
        params={
            'action': 'user.status_changed',
            'target_user_id': student['id'],
        },
    ).json()

    assert logs['total'] == 2


def test_admin_cannot_change_own_role_or_block_self(accounts):
    records, _ = accounts
    admin = records['admin']
    path = f'{BASE}/users/{admin["id"]}'

    assert admin['client'].patch(
        f'{path}/role',
        json={'role': 'student'},
    ).status_code == 409

    assert admin['client'].patch(
        f'{path}/status',
        json={'is_active': False},
    ).status_code == 409


def test_mutations_require_browser_header(accounts):
    records, _ = accounts
    admin = records['admin']['client']
    path = f'{BASE}/users/{records["student"]["id"]}'

    for suffix, body in (
        ('role', {'role': 'teacher'}),
        ('status', {'is_active': False}),
    ):
        response = admin.patch(
            f'{path}/{suffix}',
            json=body,
            headers={
                'X-DefendCode-Request': '',
            },
        )

        assert response.status_code == 403


def test_anonymous_cannot_read_admin_data():
    with TestClient(app) as client:
        assert client.get(
            f'{BASE}/users'
        ).status_code == 401

        assert client.get(
            f'{BASE}/audit'
        ).status_code == 401
