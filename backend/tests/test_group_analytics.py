import csv
import io
import os
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

if os.environ.get('POSTGRES_DB') != 'defendcode_test':
    raise RuntimeError('Используйте только defendcode_test')

from app.core.security import hash_session_token
from app.database import SessionLocal
from app.main import app
from app.models import (
    GroupMember, LabAttempt, LearningTopic, QuizAttempt, Role,
    StudyGroup, TheoryCompletion, User, UserSession, XpEvent,
)
from app.seed_learning import seed_learning
from app.services import group_analytics as service
from app.services.lab_content import LABS, LAB_VERSION


@pytest.mark.parametrize(
    'done,index',
    [(0, 0), (20, 1), (40, 2), (60, 3), (80, 4), (100, 4)],
)
def test_histogram_boundaries(done, index):
    assert service.histogram_index(done, 100) == index


@pytest.mark.parametrize(
    'text',
    ['=1+1', '+7', '-1', '@name', '\t=1', '＝1'],
)
def test_csv_formula_prefix(text):
    assert service.csv_text(text).startswith('Текст: ')


@pytest.fixture
def sample():
    people = {}

    with SessionLocal.begin() as db:
        seed_learning(db)

        roles = dict(
            db.execute(
                select(Role.name, Role.id)
            ).all()
        )

        for name, role in (
            ('owner', 'teacher'),
            ('other', 'teacher'),
            ('admin', 'admin'),
            ('student', 'student'),
            ('second', 'student'),
        ):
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

            people[name] = {
                'id': user.id,
                'token': token,
            }

        group = StudyGroup(
            name='Аналитика тест',
            teacher_id=people['owner']['id'],
            invite_code=token_urlsafe(18),
        )

        db.add(group)
        db.flush()
        group_id = group.id

        for name in ('student', 'second'):
            db.add(GroupMember(
                group_id=group_id,
                user_id=people[name]['id'],
            ))

        topics = list(db.scalars(
            select(LearningTopic.id)
            .where(LearningTopic.slug.in_(list(LABS)))
            .order_by(LearningTopic.position)
        ))

    try:
        with ExitStack() as stack:
            for record in people.values():
                client = stack.enter_context(
                    TestClient(
                        app,
                        base_url='https://testserver',
                    )
                )

                client.cookies.set(
                    'defendcode_session',
                    record['token'],
                )

                record['client'] = client

            yield people, group_id, topics

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(StudyGroup)
                .where(StudyGroup.id == group_id)
            )

            db.execute(
                delete(User).where(
                    User.id.in_([
                        person['id']
                        for person in people.values()
                    ])
                )
            )


def path(group_id, csv_file=False):
    return (
        f'/api/v1/groups/{group_id}/'
        + ('results.csv' if csv_file else 'analytics')
    )


def add_completion(db, student_id, topic_id):
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)

    db.add(TheoryCompletion(
        user_id=student_id,
        topic_id=topic_id,
        completed_at=old,
    ))

    for passed in (True, False, True):
        db.add(QuizAttempt(
            user_id=student_id,
            topic_id=topic_id,
            score=100 if passed else 0,
            correct_answers=3 if passed else 0,
            total_questions=3,
            passed=passed,
            feedback=[],
            created_at=old,
        ))

        db.add(LabAttempt(
            user_id=student_id,
            topic_id=topic_id,
            task_version=LAB_VERSION,
            source='PRIVATE_SOURCE_MARKER',
            passed=passed,
            feedback=[],
            created_at=old,
        ))


def test_empty_group(sample):
    people, group, _ = sample

    with SessionLocal.begin() as db:
        db.execute(
            delete(GroupMember)
            .where(GroupMember.group_id == group)
        )

    client = people['owner']['client']
    data = client.get(path(group)).json()

    assert data['participants'] == 0
    assert data['average_progress'] is None
    assert sum(b['count'] for b in data['histogram']) == 0
    assert len(data['topics']) == 6

    exported = client.get(path(group, True))

    rows = list(csv.reader(
        io.StringIO(
            exported.content.decode('utf-8-sig')
        ),
        delimiter=';',
    ))

    assert len(rows) == 1


def test_repeated_attempts_and_history_before_joining(sample):
    people, group, topics = sample

    with SessionLocal.begin() as db:
        add_completion(
            db,
            people['student']['id'],
            topics[0],
        )

    response = people['owner']['client'].get(path(group))

    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'

    data = response.json()

    assert data['participants'] == 2
    assert data['average_progress'] == 8.3
    assert data['finished'] == 0
    assert data['histogram'][0]['count'] == 2

    first = data['topics'][0]

    assert [
        first[key]
        for key in ('theory', 'quiz', 'lab', 'completed')
    ] == [1, 1, 1, 1]

    assert first['quiz_attempts'] == first['lab_attempts'] == 3
    assert first['quiz_failed'] == first['lab_failed'] == 1

    for private in (
        '"rows"',
        '"email"',
        '"full_name"',
        'PRIVATE_SOURCE_MARKER',
    ):
        assert private not in response.text


def test_complete_course_and_last_interval(sample):
    people, group, topics = sample

    with SessionLocal.begin() as db:
        for topic in topics:
            add_completion(
                db,
                people['student']['id'],
                topic,
            )

    data = people['owner']['client'].get(path(group)).json()

    assert data['average_progress'] == 50
    assert data['finished'] == 1

    assert [
        b['count'] for b in data['histogram']
    ] == [1, 0, 0, 0, 1]


def test_old_lab_version_ignored(sample):
    people, group, topics = sample

    with SessionLocal.begin() as db:
        db.add(LabAttempt(
            user_id=people['student']['id'],
            topic_id=topics[0],
            task_version=LAB_VERSION - 1,
            source='old',
            passed=True,
            feedback=[],
        ))

    data = people['owner']['client'].get(path(group)).json()

    assert data['average_progress'] == 0
    assert data['topics'][0]['lab_attempts'] == 0
    assert data['topics'][0]['lab'] == 0


@pytest.mark.parametrize(
    'who,status',
    [('student', 403), ('other', 404), ('admin', 404)],
)
def test_access_to_both_endpoints(sample, who, status):
    people, group, _ = sample

    for csv_file in (False, True):
        response = people[who]['client'].get(
            path(group, csv_file)
        )

        assert response.status_code == status


def test_guest_denied(sample):
    _, group, _ = sample

    with TestClient(app) as guest:
        for csv_file in (False, True):
            assert guest.get(
                path(group, csv_file)
            ).status_code == 401


def test_csv_encoding_escaping_and_zero_score(sample):
    people, group, topics = sample

    with SessionLocal.begin() as db:
        db.get(
            User,
            people['student']['id'],
        ).full_name = '\t=1+1'

        db.get(
            User,
            people['second']['id'],
        ).full_name = 'Иван; "Тест"'

        db.add(QuizAttempt(
            user_id=people['student']['id'],
            topic_id=topics[0],
            score=0,
            correct_answers=0,
            total_questions=3,
            passed=False,
            feedback=[],
        ))

    response = people['owner']['client'].get(
        path(group, True)
    )

    assert response.status_code == 200
    assert response.content.startswith(b'\xef\xbb\xbf')
    assert response.headers['Content-Type'].startswith('text/csv')
    assert 'attachment' in response.headers['Content-Disposition']
    assert response.headers['Cache-Control'] == 'no-store'

    rows = list(csv.DictReader(
        io.StringIO(
            response.content.decode('utf-8-sig')
        ),
        delimiter=';',
    ))

    assert len(rows) == 12
    assert all(None not in row for row in rows)

    student_rows = [
        row for row in rows
        if row['ID участника'] == str(people['student']['id'])
    ]

    assert all(
        row['Имя'].startswith('Текст: ')
        for row in student_rows
    )

    assert student_rows[0]['Лучший тест (%)'] == '0'
    assert student_rows[1]['Лучший тест (%)'] == ''

    assert any(
        row['Имя'] == 'Иван; "Тест"'
        for row in rows
    )


def test_current_membership_and_no_xp_changes(sample):
    people, group, topics = sample
    student = people['student']['id']

    with SessionLocal.begin() as db:
        add_completion(db, student, topics[0])

        db.add(XpEvent(
            user_id=student,
            event_key='theory:test',
            points=25,
            title='fixture',
        ))

        db.execute(
            delete(GroupMember).where(
                GroupMember.group_id == group,
                GroupMember.user_id == student,
            )
        )

    client = people['owner']['client']

    for _ in range(2):
        assert client.get(
            path(group)
        ).json()['participants'] == 1

        response = client.get(path(group, True))

        rows = list(csv.DictReader(
            io.StringIO(
                response.content.decode('utf-8-sig')
            ),
            delimiter=';',
        ))

        assert all(
            row['ID участника'] != str(student)
            for row in rows
        )

    with SessionLocal() as db:
        assert db.scalar(
            select(func.sum(XpEvent.points))
            .where(XpEvent.user_id == student)
        ) == 25

        assert db.get(
            TheoryCompletion,
            (student, topics[0]),
        ) is not None


def test_reports_are_not_limited_to_twenty_members(sample):
    people, group, _ = sample
    extras = []

    try:
        with SessionLocal.begin() as db:
            role_id = db.scalar(
                select(Role.id)
                .where(Role.name == 'student')
            )

            for _ in range(21):
                user = User(
                    email=f'{uuid4().hex}@example.com',
                    full_name='Extra',
                    password_hash='unused',
                    role_id=role_id,
                )

                db.add(user)
                db.flush()
                extras.append(user.id)

                db.add(GroupMember(
                    group_id=group,
                    user_id=user.id,
                ))

        client = people['owner']['client']

        assert client.get(
            path(group)
        ).json()['participants'] == 23

        response = client.get(path(group, True))

        rows = list(csv.reader(
            io.StringIO(
                response.content.decode('utf-8-sig')
            ),
            delimiter=';',
        ))

        assert len(rows) == 23 * 6 + 1

    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(User)
                .where(User.id.in_(extras))
            )


def test_report_limit_is_explicit(sample, monkeypatch):
    people, group, _ = sample

    monkeypatch.setattr(
        service,
        'MAX_PARTICIPANTS',
        1,
    )

    for csv_file in (False, True):
        assert people['owner']['client'].get(
            path(group, csv_file)
        ).status_code == 409
