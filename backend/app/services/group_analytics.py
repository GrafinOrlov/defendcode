import csv
import io
import unicodedata
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import case, func, select, true

from app.models import (
    GroupMember, LabAttempt, LearningTopic, QuizAttempt,
    TheoryCompletion, User,
)
from app.services.groups import GroupService
from app.services.lab_content import LABS, LAB_VERSION


MAX_PARTICIPANTS = 5000


def histogram_index(done: int, total: int) -> int:
    if total <= 0 or not 0 <= done <= total:
        raise ValueError('Некорректный прогресс')

    return min(4, done * 5 // total)


def build_report(db, user, group_id: int):
    group = GroupService(db, user).owned(group_id)

    topics = db.execute(
        select(LearningTopic.id, LearningTopic.title)
        .where(LearningTopic.slug.in_(list(LABS)))
        .order_by(LearningTopic.position, LearningTopic.id)
    ).all()

    if len(topics) != len(LABS):
        raise HTTPException(
            409,
            'Учебные темы загружены не полностью',
        )

    topic_ids = [topic.id for topic in topics]

    members = (
        select(
            User.id.label('student_id'),
            User.full_name,
            User.email,
            User.is_active,
            GroupMember.joined_at,
        )
        .join(
            GroupMember,
            GroupMember.user_id == User.id,
        )
        .where(GroupMember.group_id == group_id)
        .cte('report_members')
    )

    def aggregate(model, prefix, *conditions):
        columns = [
            model.user_id,
            model.topic_id,
            func.count().label(f'{prefix}_attempts'),
            func.max(
                case(
                    (model.passed.is_(True), 1),
                    else_=0,
                )
            ).label(f'{prefix}_passed'),
            func.sum(
                case(
                    (model.passed.is_(False), 1),
                    else_=0,
                )
            ).label(f'{prefix}_failed'),
        ]

        if model is QuizAttempt:
            columns.append(
                func.max(model.score).label('best_score')
            )

        return (
            select(*columns)
            .where(
                model.user_id.in_(
                    select(members.c.student_id)
                ),
                model.topic_id.in_(topic_ids),
                *conditions,
            )
            .group_by(model.user_id, model.topic_id)
            .subquery()
        )

    quiz = aggregate(QuizAttempt, 'quiz')

    lab = aggregate(
        LabAttempt,
        'lab',
        LabAttempt.task_version == LAB_VERSION,
    )

    query = (
        select(
            members,
            LearningTopic.id.label('topic_id'),
            LearningTopic.title.label('topic_title'),
            TheoryCompletion.user_id.is_not(None).label('theory'),
            *[
                func.coalesce(table.c[name], 0).label(name)
                for table, names in (
                    (
                        quiz,
                        ('quiz_attempts', 'quiz_passed', 'quiz_failed'),
                    ),
                    (
                        lab,
                        ('lab_attempts', 'lab_passed', 'lab_failed'),
                    ),
                )
                for name in names
            ],
            quiz.c.best_score,
        )
        .select_from(members)
        .join(LearningTopic, true())
        .outerjoin(
            TheoryCompletion,
            (TheoryCompletion.user_id == members.c.student_id)
            & (TheoryCompletion.topic_id == LearningTopic.id),
        )
        .outerjoin(
            quiz,
            (quiz.c.user_id == members.c.student_id)
            & (quiz.c.topic_id == LearningTopic.id),
        )
        .outerjoin(
            lab,
            (lab.c.user_id == members.c.student_id)
            & (lab.c.topic_id == LearningTopic.id),
        )
        .where(LearningTopic.id.in_(topic_ids))
        .order_by(
            members.c.student_id,
            LearningTopic.position,
            LearningTopic.id,
        )
        .limit(MAX_PARTICIPANTS * len(topics) + 1)
    )

    rows = [
        dict(row)
        for row in db.execute(query).mappings()
    ]

    if len(rows) > MAX_PARTICIPANTS * len(topics):
        raise HTTPException(
            409,
            'Отчёт ограничен 5000 участниками группы',
        )

    coverage = {
        topic.id: dict(
            id=topic.id,
            title=topic.title,
            theory=0,
            quiz=0,
            lab=0,
            completed=0,
            quiz_attempts=0,
            quiz_failed=0,
            lab_attempts=0,
            lab_failed=0,
        )
        for topic in topics
    }

    students = {}

    for row in rows:
        flags = [
            bool(row[key])
            for key in ('theory', 'quiz_passed', 'lab_passed')
        ]

        student_id = row['student_id']

        students[student_id] = (
            students.get(student_id, 0) + sum(flags)
        )

        item = coverage[row['topic_id']]

        for key, flag in zip(
            ('theory', 'quiz', 'lab'),
            flags,
        ):
            item[key] += int(flag)

        item['completed'] += int(all(flags))

        for key in (
            'quiz_attempts',
            'quiz_failed',
            'lab_attempts',
            'lab_failed',
        ):
            item[key] += row[key]

    total_steps = len(LABS) * 3
    frequencies = [0] * 5

    for done in students.values():
        frequencies[
            histogram_index(done, total_steps)
        ] += 1

    return {
        'group_id': group.id,
        'group_name': group.name,
        'generated_at': datetime.now(timezone.utc),
        'lab_version': LAB_VERSION,
        'participants': len(students),
        'total_steps': total_steps,
        'average_progress': (
            round(
                sum(students.values()) * 100
                / (len(students) * total_steps),
                1,
            )
            if students else None
        ),
        'finished': sum(
            done == total_steps
            for done in students.values()
        ),
        'histogram': [
            {
                'start': i * 20,
                'end': (i + 1) * 20,
                'count': count,
            }
            for i, count in enumerate(frequencies)
        ],
        'topics': list(coverage.values()),
        'rows': rows,
    }


def csv_text(value: object) -> str:
    # Убираем управляющие символы и нейтрализуем начало формулы.
    text = ''.join(
        ' '
        if unicodedata.category(char).startswith('C')
        else char
        for char in str(value)
    )

    probe = unicodedata.normalize('NFKC', text).lstrip()

    return (
        'Текст: ' + text
        if probe.startswith(('=', '+', '-', '@'))
        else text
    )


def utc_text(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc).isoformat()


def make_csv(report: dict) -> bytes:
    stream = io.StringIO(newline='')

    writer = csv.writer(
        stream,
        delimiter=';',
        quoting=csv.QUOTE_ALL,
    )

    writer.writerow([
        'Сформировано (UTC)',
        'ID группы',
        'Группа',
        'ID участника',
        'Имя',
        'Email',
        'Аккаунт',
        'Вступление (UTC)',
        'Тема',
        'Теория изучена',
        'Тест зачтён',
        'Попытки теста',
        'Неуспешные попытки теста',
        'Лучший тест (%)',
        'Практика зачтена',
        'Попытки практики',
        'Неуспешные попытки практики',
        'Версия лабораторных',
    ])

    for row in report['rows']:
        writer.writerow([
            utc_text(report['generated_at']),
            report['group_id'],
            csv_text(report['group_name']),
            row['student_id'],
            csv_text(row['full_name']),
            csv_text(row['email']),
            'Активен' if row['is_active'] else 'Заблокирован',
            utc_text(row['joined_at']),
            csv_text(row['topic_title']),
            'Да' if row['theory'] else 'Нет',
            'Да' if row['quiz_passed'] else 'Нет',
            row['quiz_attempts'],
            row['quiz_failed'],
            (
                row['best_score']
                if row['best_score'] is not None
                else ''
            ),
            'Да' if row['lab_passed'] else 'Нет',
            row['lab_attempts'],
            row['lab_failed'],
            report['lab_version'],
        ])

    return stream.getvalue().encode('utf-8-sig')
