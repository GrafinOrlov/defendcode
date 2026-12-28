from pathlib import Path
import os
import re
import secrets
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
TAG = 'v4.5.17'
REPOSITORY = 'https://github.com/moodle/moodle.git'


def run(*args):
    return subprocess.check_output(
        args,
        cwd=ROOT,
        text=True,
    ).strip()


def main():
    if run('git', 'ls-files', '--', '.local'):
        raise SystemExit(
            '.local уже отслеживается Git. '
            'Остановитесь перед настройкой.'
        )

    ignored = subprocess.run(
        [
            'git',
            'check-ignore',
            '-q',
            '.local/moodle/stack.env',
        ],
        cwd=ROOT,
    )

    if ignored.returncode != 0:
        raise SystemExit(
            'Сначала добавьте /.local/ в .gitignore.'
        )

    folder = ROOT / '.local/moodle'
    folder.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700,
    )
    os.chmod(folder, 0o700)

    source = folder / 'src'

    if not source.exists():
        with tempfile.TemporaryDirectory(
            dir=folder,
        ) as temp:
            checkout = Path(temp) / 'src'

            subprocess.run(
                [
                    'git',
                    'clone',
                    '--depth',
                    '1',
                    '--branch',
                    TAG,
                    REPOSITORY,
                    str(checkout),
                ],
                check=True,
            )

            checkout.rename(source)

    head = run(
        'git',
        '-C',
        str(source),
        'rev-parse',
        'HEAD',
    )

    expected = run(
        'git',
        '-C',
        str(source),
        'rev-parse',
        f'{TAG}^{{commit}}',
    )

    if head != expected:
        raise SystemExit(
            'В .local/moodle/src другая версия. '
            'Автоматически её не меняем.'
        )

    env = folder / 'stack.env'

    if not env.exists():
        descriptor = os.open(
            env,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )

        with os.fdopen(
            descriptor,
            'w',
            encoding='utf-8',
        ) as handle:
            handle.write(
                'MOODLE_DB_PASSWORD='
                + secrets.token_hex(24)
                + '\n'
            )

    if not re.fullmatch(
        r'MOODLE_DB_PASSWORD=[0-9a-f]{48}\n?',
        env.read_text(encoding='utf-8'),
    ):
        raise SystemExit(
            'Неожиданный stack.env. '
            'Существующий пароль не заменён.'
        )

    os.chmod(env, 0o600)

    template = ROOT / 'infra/moodle-local/config.php'
    config = source / 'config.php'

    if (
        config.exists()
        and config.read_bytes() != template.read_bytes()
    ):
        raise SystemExit(
            'config.php уже изменён. '
            'Не перезаписываем его автоматически.'
        )

    shutil.copyfile(template, config)

    docs = ROOT / 'docs'
    docs.mkdir(exist_ok=True)

    (docs / 'moodle-local-version.txt').write_text(
        f'Moodle source: {REPOSITORY}\n'
        f'Tag: {TAG}\n'
        f'Commit: {head}\n'
        'PHP image: moodlehq/moodle-php-apache:8.3\n'
        'Database image: postgres:16\n'
        'Proxy image: nginx:stable-alpine\n'
        'These image tags are not immutable digests.\n',
        encoding='utf-8',
    )

    print(
        'Исходники подготовлены. '
        'Пароль БД сохранён локально и не выводится.'
    )

    print(
        'Повторный запуск не меняет пароль '
        'или версию Moodle.'
    )

    print(
        'Далее: sh scripts/moodle-local.sh up -d'
    )


if __name__ == '__main__':
    main()
