from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.database import get_db
from app.routers import moodle
from app.schemas.auth import UserResponse
from app.services.moodle import MoodleCheck, MoodleError


BASE = '/api/v1/integrations/moodle'


@pytest.fixture
def api(monkeypatch):
    for key in (
        'MOODLE_URL',
        'MOODLE_TOKEN',
        'MOODLE_ALLOW_LOCAL_HTTP',
    ):
        monkeypatch.delenv(key, raising=False)

    app = FastAPI()
    app.include_router(
        moodle.router,
        prefix='/api/v1',
    )

    db = MagicMock()
    current = {'role': 'admin'}

    def identity():
        if current['role'] is None:
            raise HTTPException(
                401,
                'Необходима авторизация',
            )

        return UserResponse(
            id=1,
            email='admin@example.com',
            full_name='Test',
            role=current['role'],
            is_active=True,
        )

    app.dependency_overrides[get_current_user] = identity
    app.dependency_overrides[get_db] = lambda: db

    # Проверяем HTTP-логику без настоящей БД.
    # Ответ при превышении лимита проверяется отдельно.
    app.dependency_overrides[
        moodle.check_quota
    ] = lambda: None

    with TestClient(
        app,
        headers={
            'X-DefendCode-Request': '1',
        },
    ) as client:
        yield client, db, current


@pytest.mark.parametrize('role,status', [
    (None, 401),
    ('student', 403),
    ('teacher', 403),
])
def test_access(api, role, status):
    client, _, current = api
    current['role'] = role

    assert client.get(BASE).status_code == status

    assert client.post(
        BASE + '/check'
    ).status_code == status


def test_not_configured_has_no_fake_success(api):
    client, db, _ = api

    response = client.get(BASE)

    assert response.json()['state'] == 'not_configured'
    assert response.headers['Cache-Control'] == 'no-store'

    db.add.assert_not_called()

    assert client.post(
        BASE + '/check'
    ).status_code == 503

    assert (
        db.add.call_args.args[0].new_value['result']
        == 'failed'
    )


def test_header_required(api):
    client, _, _ = api

    response = client.post(
        BASE + '/check',
        headers={
            'X-DefendCode-Request': '',
        },
    )

    assert response.status_code == 403


def test_config_and_check_hide_token(api, monkeypatch):
    client, db, _ = api
    token = 't' * 32

    monkeypatch.setenv(
        'MOODLE_URL',
        'https://moodle.example.test',
    )
    monkeypatch.setenv('MOODLE_TOKEN', token)

    assert client.get(BASE).json()['state'] == 'configured'
    assert token not in client.get(BASE).text

    monkeypatch.setattr(
        moodle.MoodleClient,
        'check',
        lambda self: MoodleCheck(
            checked_at=datetime.now(timezone.utc),
            site_name='Test',
            release='test',
            service_user_id=7,
            courses=[],
        ),
    )

    result = client.post(BASE + '/check')

    assert result.status_code == 200
    assert token not in result.text

    event = db.add.call_args.args[0]

    assert event.new_value == {
        'result': 'success',
        'courses': 0,
    }

    assert token not in str(event.new_value)


def test_configuration_error_is_safe(api, monkeypatch):
    client, _, _ = api

    monkeypatch.setenv(
        'MOODLE_URL',
        'https://moodle.example.test',
    )

    assert client.get(BASE).json()['state'] == 'invalid'


def test_error_audited(api, monkeypatch):
    client, db, _ = api

    monkeypatch.setenv(
        'MOODLE_URL',
        'https://moodle.example.test',
    )
    monkeypatch.setenv(
        'MOODLE_TOKEN',
        't' * 32,
    )

    def failure(self):
        raise MoodleError(
            'timeout',
            'Истекло время ожидания.',
            504,
        )

    monkeypatch.setattr(
        moodle.MoodleClient,
        'check',
        failure,
    )

    assert client.post(
        BASE + '/check'
    ).status_code == 504

    assert db.add.call_args.args[0].new_value == {
        'result': 'failed',
        'code': 'timeout',
    }


def test_quota_response(monkeypatch):
    monkeypatch.setattr(
        moodle.RateLimitService,
        'consume',
        lambda *args: False,
    )

    actor = UserResponse(
        id=1,
        email='admin@example.com',
        full_name='Test',
        role='admin',
        is_active=True,
    )

    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        moodle.check_quota(db, actor)

    assert exc.value.status_code == 429
    assert exc.value.headers['Retry-After'] == '60'

    db.commit.assert_called_once()
