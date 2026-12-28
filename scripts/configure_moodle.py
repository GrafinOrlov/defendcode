from getpass import getpass
from pathlib import Path
import os
import re
import subprocess
import tempfile
from urllib.parse import urlsplit


def main():
    root = Path(__file__).resolve().parents[1]
    path = root / '.env'

    if not path.is_file():
        raise SystemExit(
            'Сначала настройте основной .env проекта.'
        )

    tracked = subprocess.run(
        ['git', 'ls-files', '--error-unmatch', '--', '.env'],
        cwd=root,
        capture_output=True,
    )

    ignored = subprocess.run(
        ['git', 'check-ignore', '-q', '.env'],
        cwd=root,
    )

    if (
        tracked.returncode == 0
        or ignored.returncode != 0
    ):
        raise SystemExit(
            '.env должен быть исключён из Git. '
            'Настройки не записаны.'
        )

    url = input(
        'Корневой адрес Moodle (без /webservice/...): '
    ).strip().rstrip('/')

    try:
        parts = urlsplit(url)
        port = parts.port

    except ValueError:
        raise SystemExit('Некорректный адрес.') from None

    if (
        parts.scheme not in {'https', 'http'}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or port == 0
        or not re.fullmatch(
            r'[A-Za-z0-9:/._%~\[\]-]+',
            url,
        )
        or parts.path.endswith('.php')
    ):
        raise SystemExit(
            'Укажите адрес сайта без токена, '
            'параметров и учётных данных.'
        )

    local = parts.scheme == 'http'

    if local and parts.hostname not in {
        'localhost',
        '127.0.0.1',
        '::1',
        'host.docker.internal',
    }:
        raise SystemExit(
            'Для внешнего Moodle требуется HTTPS.'
        )

    if local and input(
        'Это ваш локальный учебный стенд? [y/N]: '
    ).lower() != 'y':
        raise SystemExit('Настройки не изменены.')

    token = getpass(
        'Токен Moodle (ввод скрыт): '
    ).strip()

    if not re.fullmatch(
        r'[A-Za-z0-9]{16,128}',
        token,
    ):
        raise SystemExit(
            'Неожиданный формат токена. '
            'Настройки не изменены.'
        )

    source = path.read_text(encoding='utf-8')

    source = re.sub(
        r'(?m)^[ \t]*(?:export[ \t]+)?'
        r'MOODLE_(?:URL|TOKEN|ALLOW_LOCAL_HTTP)'
        r'[ \t]*=.*(?:\n|$)',
        '',
        source,
    )

    source = source.rstrip() + (
        f'\n\nMOODLE_URL={url}\n'
        f'MOODLE_TOKEN={token}\n'
        f'MOODLE_ALLOW_LOCAL_HTTP={str(local).lower()}\n'
    )

    name = None

    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            dir=root,
            prefix='.env.moodle-',
            delete=False,
        ) as handle:
            name = handle.name
            os.chmod(name, 0o600)
            handle.write(source)

        os.replace(name, path)
        name = None

    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)

    print(
        'Настройки сохранены в локальном .env. '
        'Токен не выводится.'
    )
    print(
        'Пересоздайте backend, затем проверьте связь '
        'в интерфейсе.'
    )


if __name__ == '__main__':
    main()
