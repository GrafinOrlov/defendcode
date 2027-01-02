import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

FUNCTIONS = (
    'core_webservice_get_site_info',
    'core_enrol_get_users_courses',
)

MAX_BYTES = 2 * 1024 * 1024


class MoodleError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status: int = 502,
    ):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class MoodleConfig:
    url: str
    token: SecretStr

    @property
    def endpoint(self):
        return self.url + '/webservice/rest/server.php'


def read_config() -> MoodleConfig | None:
    url = os.getenv('MOODLE_URL', '').strip().rstrip('/')
    token = os.getenv('MOODLE_TOKEN', '').strip()

    if not url and not token:
        return None

    invalid = MoodleError(
        'configuration',
        'Проверьте MOODLE_URL и MOODLE_TOKEN на сервере.',
        503,
    )

    try:
        parts = urlsplit(url)
        port = parts.port
        httpx.URL(url)

    except (ValueError, httpx.InvalidURL):
        raise invalid from None

    if (
        not parts.hostname
        or not token
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or any(
            char.isspace() or ord(char) < 32
            for char in url
        )
        or '\\' in url
        or port == 0
        or parts.path.endswith('.php')
        or not re.fullmatch(r'[A-Za-z0-9]{16,128}', token)
    ):
        raise invalid

    local_http = (
        parts.scheme == 'http'
        and os.getenv(
            'MOODLE_ALLOW_LOCAL_HTTP',
            'false',
        ).lower() == 'true'
        and parts.hostname in {
            'localhost',
            '127.0.0.1',
            '::1',
            'host.docker.internal',
        }
    )

    if parts.scheme != 'https' and not local_http:
        raise MoodleError(
            'configuration',
            'Нужен HTTPS. HTTP разрешён только для локального стенда '
            'при MOODLE_ALLOW_LOCAL_HTTP=true.',
            503,
        )

    return MoodleConfig(
        url=url,
        token=SecretStr(token),
    )


class RemoteFunction(BaseModel):
    name: str = Field(max_length=200)


class RemoteSite(BaseModel):
    sitename: str = Field(max_length=1000)
    release: str = Field(
        default='Не указана',
        max_length=200,
    )
    userid: int = Field(strict=True, gt=0)
    functions: list[RemoteFunction] = Field(max_length=3000)


class MoodleCourse(BaseModel):
    id: int = Field(strict=True, gt=0)
    fullname: str = Field(max_length=1000)
    shortname: str = Field(max_length=500)


class MoodleCheck(BaseModel):
    checked_at: datetime
    site_name: str
    release: str
    service_user_id: int
    courses: list[MoodleCourse]


class MoodleClient:
    allowed_functions = FUNCTIONS
    def __init__(
        self,
        config: MoodleConfig,
        transport=None,
    ):
        self.config = config
        self.transport = transport

    def _call(self, client, function, **params):
        if function not in self.allowed_functions:
            raise MoodleError(
                'function',
                'Функция не разрешена адаптером.',
            )

        body = {
            **params,
            'wstoken': self.config.token.get_secret_value(),
            'wsfunction': function,
            'moodlewsrestformat': 'json',
        }

        try:
            with client.stream(
                'POST',
                self.config.endpoint,
                data=body,
            ) as response:
                if response.is_redirect:
                    raise MoodleError(
                        'redirect',
                        'Moodle перенаправляет запрос. '
                        'Укажите окончательный адрес сайта.',
                    )

                if response.status_code != 200:
                    raise MoodleError(
                        'http',
                        'Moodle вернул ошибку HTTP. '
                        'Проверьте доступность сервиса.',
                    )

                content = bytearray()

                for chunk in response.iter_bytes(
                    chunk_size=65536,
                ):
                    content.extend(chunk)

                    if len(content) > MAX_BYTES:
                        raise MoodleError(
                            'size',
                            'Ответ Moodle превышает 2 МиБ.',
                        )

        except httpx.TimeoutException:
            raise MoodleError(
                'timeout',
                'Истекло время ожидания Moodle.',
                504,
            ) from None

        except httpx.RequestError:
            raise MoodleError(
                'network',
                'Не удалось подключиться к Moodle. '
                'Проверьте адрес, сеть и TLS.',
            ) from None

        try:
            data = json.loads(content)

        except (
            ValueError,
            UnicodeDecodeError,
            RecursionError,
        ):
            raise MoodleError(
                'format',
                'Moodle вернул некорректный JSON.',
            ) from None

        if isinstance(data, dict) and (
            'exception' in data or 'errorcode' in data
        ):
            # Не передаём удалённые message/debuginfo:
            # они могут содержать чувствительные данные.
            raise MoodleError(
                'remote',
                'Moodle отклонил запрос. Проверьте токен, '
                'функции сервиса и права пользователя.',
            )

        return data

    def check(self) -> MoodleCheck:
        try:
            with httpx.Client(
                transport=self.transport,
                timeout=httpx.Timeout(10, connect=3),
                follow_redirects=False,
                trust_env=False,
                headers={'Accept': 'application/json'},
            ) as client:
                site = RemoteSite.model_validate(
                    self._call(client, FUNCTIONS[0])
                )

                available = {
                    item.name
                    for item in site.functions
                }

                if not set(FUNCTIONS) <= available:
                    raise MoodleError(
                        'functions',
                        'Внешний сервис Moodle не содержит '
                        'обе нужные функции.',
                    )

                raw = self._call(
                    client,
                    FUNCTIONS[1],
                    userid=site.userid,
                    returnusercount=0,
                )

                if (
                    not isinstance(raw, list)
                    or len(raw) > 1000
                ):
                    raise MoodleError(
                        'format',
                        'Неожиданный список курсов Moodle.',
                    )

                courses = [
                    MoodleCourse.model_validate(item)
                    for item in raw
                ]

                if len({
                    item.id for item in courses
                }) != len(courses):
                    raise MoodleError(
                        'format',
                        'Moodle вернул повторяющиеся ID курсов.',
                    )

        except ValidationError:
            raise MoodleError(
                'format',
                'Структура ответа Moodle не соответствует API.',
            ) from None

        return MoodleCheck(
            checked_at=datetime.now(timezone.utc),
            site_name=site.sitename,
            release=site.release,
            service_user_id=site.userid,
            courses=courses,
        )
