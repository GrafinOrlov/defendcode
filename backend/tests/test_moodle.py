from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr

from app.services.moodle import (
    FUNCTIONS,
    MAX_BYTES,
    MoodleClient,
    MoodleConfig,
    MoodleError,
    read_config,
)


TOKEN = 't' * 32  # Искусственное значение, не действующий ключ.

SITE = {
    'sitename': 'Local Moodle',
    'userid': 7,
    'release': 'test',
    'functions': [
        {'name': name}
        for name in FUNCTIONS
    ],
}

COURSES = [{
    'id': 9,
    'fullname': 'Безопасная разработка',
    'shortname': 'DC',
}]


@pytest.fixture(autouse=True)
def config_env(monkeypatch):
    for name in (
        'MOODLE_URL',
        'MOODLE_TOKEN',
        'MOODLE_ALLOW_LOCAL_HTTP',
    ):
        monkeypatch.delenv(name, raising=False)


def client(handler):
    return MoodleClient(
        MoodleConfig(
            'https://moodle.example.test',
            SecretStr(TOKEN),
        ),
        transport=httpx.MockTransport(handler),
    )


def test_not_configured():
    assert read_config() is None


@pytest.mark.parametrize('url', [
    'http://external.example.test',
    'https://name:password@example.test',
    'https://example.test/?token=secret',
    'https://example.test/#fragment',
    'https://example.test:bad',
    'file:///etc/passwd',
    'https://example.test/webservice/rest/server.php',
])
def test_bad_configuration(monkeypatch, url):
    monkeypatch.setenv('MOODLE_URL', url)
    monkeypatch.setenv('MOODLE_TOKEN', TOKEN)

    with pytest.raises(MoodleError):
        read_config()


def test_local_http_requires_explicit_permission(monkeypatch):
    monkeypatch.setenv(
        'MOODLE_URL',
        'http://host.docker.internal:8100',
    )
    monkeypatch.setenv('MOODLE_TOKEN', TOKEN)

    with pytest.raises(MoodleError):
        read_config()

    monkeypatch.setenv(
        'MOODLE_ALLOW_LOCAL_HTTP',
        'true',
    )

    assert (
        read_config().url
        == 'http://host.docker.internal:8100'
    )


def test_token_redacted(monkeypatch):
    monkeypatch.setenv(
        'MOODLE_URL',
        'https://example.test/moodle/',
    )
    monkeypatch.setenv('MOODLE_TOKEN', TOKEN)

    settings = read_config()

    assert TOKEN not in repr(settings)

    assert settings.endpoint == (
        'https://example.test/moodle/'
        'webservice/rest/server.php'
    )


def test_real_protocol_parameters_and_filtered_output():
    calls = []

    def handler(request):
        assert request.method == 'POST'
        assert not request.url.query
        assert TOKEN not in str(request.url)

        fields = parse_qs(request.content.decode())

        assert fields['wstoken'] == [TOKEN]
        assert fields['moodlewsrestformat'] == ['json']

        calls.append(fields['wsfunction'][0])

        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    **SITE,
                    'private_field': 'hidden',
                },
            )

        assert fields['userid'] == ['7']
        assert fields['returnusercount'] == ['0']

        return httpx.Response(
            200,
            json=[{
                **COURSES[0],
                'summary': 'not needed',
            }],
        )

    result = client(handler).check()

    assert calls == list(FUNCTIONS)
    assert result.courses[0].id == 9
    assert TOKEN not in result.model_dump_json()
    assert 'private_field' not in result.model_dump_json()
    assert 'summary' not in result.model_dump_json()


def test_empty_courses_is_success():
    def handler(request):
        fn = parse_qs(
            request.content.decode()
        )['wsfunction'][0]

        return httpx.Response(
            200,
            json=SITE if fn == FUNCTIONS[0] else [],
        )

    assert client(handler).check().courses == []


def test_missing_function_stops_before_second_request():
    calls = []

    def handler(request):
        calls.append(request)

        return httpx.Response(
            200,
            json={**SITE, 'functions': []},
        )

    with pytest.raises(MoodleError) as exc:
        client(handler).check()

    assert exc.value.code == 'functions'
    assert len(calls) == 1


@pytest.mark.parametrize('mode,code', [
    ('redirect', 'redirect'),
    ('http', 'http'),
    ('json', 'format'),
    ('remote', 'remote'),
    ('size', 'size'),
    ('timeout', 'timeout'),
    ('network', 'network'),
    ('shape', 'format'),
])
def test_safe_failures(mode, code):
    calls = []

    def handler(request):
        calls.append(request)

        if mode == 'timeout':
            raise httpx.ReadTimeout(
                TOKEN,
                request=request,
            )

        if mode == 'network':
            raise httpx.ConnectError(
                TOKEN,
                request=request,
            )

        if mode == 'redirect':
            return httpx.Response(
                302,
                headers={
                    'Location': 'https://other.example.test',
                },
            )

        if mode == 'http':
            return httpx.Response(500, text=TOKEN)

        if mode == 'json':
            return httpx.Response(
                200,
                text='<html>login</html>',
            )

        if mode == 'size':
            return httpx.Response(
                200,
                content=b'x' * (MAX_BYTES + 1),
            )

        if mode == 'shape':
            return httpx.Response(
                200,
                json={'userid': True},
            )

        return httpx.Response(
            200,
            json={
                'exception': 'webservice_access_exception',
                'errorcode': 'invalidtoken',
                'message': TOKEN,
                'debuginfo': TOKEN,
            },
        )

    with pytest.raises(MoodleError) as exc:
        client(handler).check()

    assert exc.value.code == code
    assert TOKEN not in str(exc.value)
    assert len(calls) == 1


def test_duplicate_courses_rejected():
    def handler(request):
        fn = parse_qs(
            request.content.decode()
        )['wsfunction'][0]

        return httpx.Response(
            200,
            json=(
                SITE
                if fn == FUNCTIONS[0]
                else COURSES * 2
            ),
        )

    with pytest.raises(MoodleError) as exc:
        client(handler).check()

    assert exc.value.code == 'format'
