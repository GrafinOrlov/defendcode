from dataclasses import dataclass
from collections.abc import Callable
from html import escape
from hmac import compare_digest

from app.core.security import hash_password, verify_password


LAB_VERSION = 1
SQL = 'SELECT name FROM learners WHERE name = ?'


@dataclass(frozen=True)
class Case:
    group: str
    label: str
    args: tuple
    check: Callable[[object], bool]


@dataclass(frozen=True)
class Lab:
    title: str
    description: str
    params: tuple[str, ...]
    starter: str
    reference: str
    hint: str
    helpers: dict
    cases: tuple[Case, ...]


def equals(expected):
    return lambda value: type(value) is type(expected) and value == expected


def query_check(name, secure):
    def check(value):
        bound = value == (SQL, (name,))

        legacy = value == (
            "SELECT name FROM learners WHERE name = '" + name + "'",
            (),
        )

        return bound or (not secure and legacy)

    return check


def escape_html(value):
    if type(value) is not str or len(value) > 1024:
        raise ValueError('Invalid text')

    return escape(value, quote=True)


def valid_token(expected, supplied):
    if type(expected) is not str or type(supplied) is not str:
        return False

    return bool(expected) and compare_digest(
        expected.encode('utf-8'),
        supplied.encode('utf-8'),
    )


@dataclass(frozen=True)
class Digest:
    value: str


def secure_hash(value):
    if type(value) is not str or not 1 <= len(value) <= 128:
        raise ValueError('Invalid password')

    return Digest(hash_password(value))


def password_check(password, secure):
    def check(value):
        if isinstance(value, Digest):
            return verify_password(password, value.value)

        return (
            not secure
            and type(value) is str
            and value == password
        )

    return check


def is_integer(value):
    return type(value) is int


def f(label, args, expected):
    return Case('functional', label, args, equals(expected))


def s(label, args, expected):
    return Case('security', label, args, equals(expected))


LABS = {
    'sql-injection': Lab(
        'Параметризованный запрос',

        'Верните пару (SQL, параметры). Запрос должен искать ученика '
        'по имени в условной таблице learners. Используйте один символ ? '
        'для значения и кортеж из одного элемента. Запрос не выполняется.',

        ('name',),

        'def solve(name):\n'
        '    return ("SELECT name FROM learners WHERE name = \'" + name + "\'", ())',

        'def solve(name):\n'
        '    return ("SELECT name FROM learners WHERE name = ?", (name,))',

        'Отделите текст SQL от имени. Кортеж из одного элемента: (name,).',

        {},

        (
            Case(
                'functional',
                'Поиск по обычному имени',
                ('Anna',),
                query_check('Anna', False),
            ),
            Case(
                'functional',
                'Поиск по другому имени',
                ('Ivan',),
                query_check('Ivan', False),
            ),
            Case(
                'security',
                'Имя с апострофом передаётся параметром',
                ("O'Neil",),
                query_check("O'Neil", True),
            ),
            Case(
                'security',
                'Пользовательское значение не изменяет SQL',
                ('Два слова',),
                query_check('Два слова', True),
            ),
        ),
    ),

    'xss': Lab(
        'Безопасный вывод текста',

        'Верните строку для текстового контекста HTML. '
        'Доступна учебная функция escape_html(text), экранирующая HTML.',

        ('text',),

        'def solve(text):\n'
        '    return text',

        'def solve(text):\n'
        '    return escape_html(text)',

        'Обычный текст должен остаться читаемым, а разметка — стать текстом.',

        {'escape_html': escape_html},

        (
            f(
                'Обычный текст сохранён',
                ('Привет',),
                'Привет',
            ),
            f('Пустая строка сохранена', ('',), ''),
            s(
                'Символы разметки экранированы',
                ('<b>Текст</b>',),
                '&lt;b&gt;Текст&lt;/b&gt;',
            ),
            s(
                'Амперсанд экранирован',
                ('A & B',),
                'A &amp; B',
            ),
        ),
    ),

    'csrf': Lab(
        'Проверка токена запроса',

        'Разрешите изменение только методом POST при совпадении '
        'непустого ожидаемого и переданного токенов. '
        'Доступна функция valid_token(expected, supplied).',

        ('method', 'expected', 'supplied'),

        'def solve(method, expected, supplied):\n'
        '    return method == "POST"',

        'def solve(method, expected, supplied):\n'
        '    return method == "POST" and valid_token(expected, supplied)',

        'Проверяйте и метод, и токен. Пустой токен недопустим.',

        {'valid_token': valid_token},

        (
            f(
                'Допустимый запрос разрешён',
                ('POST', 'alpha', 'alpha'),
                True,
            ),
            f(
                'Другой допустимый токен',
                ('POST', 'beta', 'beta'),
                True,
            ),
            s(
                'Чужой токен отклонён',
                ('POST', 'alpha', 'beta'),
                False,
            ),
            s(
                'Пустые токены отклонены',
                ('POST', '', ''),
                False,
            ),
            s(
                'GET не изменяет данные',
                ('GET', 'alpha', 'alpha'),
                False,
            ),
        ),
    ),

    'access-control': Lab(
        'Проверка прав доступа',

        'Верните True только для авторизованного владельца ресурса '
        'или авторизованного администратора. Иначе верните False.',

        ('authenticated', 'role', 'user_id', 'owner_id'),

        'def solve(authenticated, role, user_id, owner_id):\n'
        '    return authenticated',

        'def solve(authenticated, role, user_id, owner_id):\n'
        '    return authenticated and (role == "admin" or user_id == owner_id)',

        'Проверяйте принадлежность объекта, роль и наличие авторизации.',

        {},

        (
            f(
                'Владелец получает доступ',
                (True, 'student', 1, 1),
                True,
            ),
            f(
                'Администратор получает доступ',
                (True, 'admin', 3, 1),
                True,
            ),
            s(
                'Чужой объект недоступен',
                (True, 'student', 2, 1),
                False,
            ),
            s(
                'Гость не получает доступ',
                (False, 'admin', 1, 1),
                False,
            ),
        ),
    ),

    'password-storage': Lab(
        'Хеширование пароля',

        'Передайте пароль доверенной функции secure_hash(password). '
        'Она использует Argon2id приложения и возвращает закрытый '
        'объект результата. Проверяются только искусственные пароли.',

        ('password',),

        'def solve(password):\n'
        '    return password',

        'def solve(password):\n'
        '    return secure_hash(password)',

        'Храните результат специализированного хеширования, а не исходную строку.',

        {'secure_hash': secure_hash},

        (
            Case(
                'functional',
                'Сохранена возможность проверки пароля',
                ('DemoPass-One!',),
                password_check('DemoPass-One!', False),
            ),
            Case(
                'security',
                'Результат Argon2id проверяет другой пароль',
                ('DemoPass-Two!',),
                password_check('DemoPass-Two!', True),
            ),
        ),
    ),

    'input-validation': Lab(
        'Проверка входного значения',

        'Разрешите только целое число от 1 до 100 включительно. '
        'Доступна функция is_integer(value), отличающая int от bool.',

        ('value',),

        'def solve(value):\n'
        '    return True',

        'def solve(value):\n'
        '    return is_integer(value) and 1 <= value <= 100',

        'Сначала проверьте тип, затем обе границы диапазона.',

        {'is_integer': is_integer},

        (
            f('Нижняя граница разрешена', (1,), True),
            f('Верхняя граница разрешена', (100,), True),
            f('Число внутри диапазона разрешено', (47,), True),
            s('Ноль отклонён', (0,), False),
            s('Число выше диапазона отклонено', (101,), False),
            s('Строка отклонена', ('50',), False),
            s('Логическое значение отклонено', (True,), False),
        ),
    ),
}
