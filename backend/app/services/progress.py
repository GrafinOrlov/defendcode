from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    LabAttempt,
    LearningTopic,
    QuizAttempt,
    TheoryCompletion,
    XpEvent,
)
from app.services.lab_content import LABS, LAB_VERSION


REWARDS = {
    'theory': 25,
    'quiz': 50,
    'lab': 100,
    'topic': 50,
}

LEVELS = (
    0, 100, 250, 450,
    700, 1000, 1300, 1550,
)

COURSE_KEY = 'course:core-v1'

STEPS = (
    'theory_completed',
    'quiz_passed',
    'lab_passed',
)


def topic_states(
    db: Session,
    user_id: int,
) -> list[dict]:
    topics = db.scalars(
        select(LearningTopic)
        .where(
            LearningTopic.slug.in_(list(LABS))
        )
        .order_by(
            LearningTopic.position,
            LearningTopic.id,
        )
    ).all()

    theory = set(db.scalars(
        select(TheoryCompletion.topic_id)
        .where(
            TheoryCompletion.user_id == user_id
        )
    ))

    quizzes = set(db.scalars(
        select(QuizAttempt.topic_id)
        .distinct()
        .where(
            QuizAttempt.user_id == user_id,
            QuizAttempt.passed.is_(True),
        )
    ))

    labs = set(db.scalars(
        select(LabAttempt.topic_id)
        .distinct()
        .where(
            LabAttempt.user_id == user_id,
            LabAttempt.passed.is_(True),
            LabAttempt.task_version == LAB_VERSION,
        )
    ))

    return [
        {
            'id': topic.id,
            'slug': topic.slug,
            'title': topic.title,
            'theory_completed': topic.id in theory,
            'quiz_passed': topic.id in quizzes,
            'lab_passed': topic.id in labs,
        }
        for topic in topics
    ]


def reward_plan(
    topics: list[dict],
) -> list[dict]:
    rows = []

    labels = {
        'theory': 'Теория',
        'quiz': 'Тест',
        'lab': 'Практика',
        'topic': 'Тема завершена',
    }

    for topic in topics:
        done = dict(zip(
            ('theory', 'quiz', 'lab'),
            (topic[key] for key in STEPS),
        ))

        done['topic'] = all(done.values())

        for kind, completed in done.items():
            if completed:
                rows.append({
                    'event_key': f'{kind}:{topic["id"]}',
                    'points': REWARDS[kind],
                    'title': (
                        f'{labels[kind]}: '
                        f'{topic["title"]}'
                    ),
                })

    complete = (
        {topic['slug'] for topic in topics}
        == set(LABS)
        and all(
            topic[key]
            for topic in topics
            for key in STEPS
        )
    )

    if complete:
        rows.append({
            'event_key': COURSE_KEY,
            'points': 200,
            'title': 'Базовый курс завершён',
        })

    return rows


def sync_rewards(
    db: Session,
    user_id: int,
) -> int:
    # Не commit: результат и XP остаются
    # в одной общей транзакции.
    db.flush()

    db.execute(
        select(
            func.pg_advisory_xact_lock(
                8642027,
                user_id,
            )
        )
    )

    rows = reward_plan(
        topic_states(db, user_id)
    )

    if not rows:
        return 0

    statement = (
        insert(XpEvent)
        .values([
            dict(row, user_id=user_id)
            for row in rows
        ])
        .on_conflict_do_nothing(
            index_elements=[
                'user_id',
                'event_key',
            ]
        )
        .returning(XpEvent.points)
    )

    return sum(db.scalars(statement))


def level_info(xp: int) -> dict:
    index = max(
        index
        for index, threshold in enumerate(LEVELS)
        if xp >= threshold
    )

    start = LEVELS[index]

    target = (
        LEVELS[index + 1]
        if index + 1 < len(LEVELS)
        else None
    )

    return {
        'number': index + 1,
        'next_xp': target,
        'remaining': (
            max(0, target - xp)
            if target is not None
            else 0
        ),
        'percent': (
            min(
                100,
                (xp - start) * 100 // (target - start),
            )
            if target
            else 100
        ),
    }


def get_progress(
    db: Session,
    user_id: int,
) -> dict:
    topics = topic_states(db, user_id)

    events = db.scalars(
        select(XpEvent)
        .where(XpEvent.user_id == user_id)
        .order_by(
            XpEvent.created_at,
            XpEvent.event_key,
        )
    ).all()

    xp = sum(
        event.points
        for event in events
    )

    rules = [
        (
            'first-theory',
            'Первый урок',
            'Изучить одну теорию',
            'theory:',
            1,
        ),
        (
            'first-quiz',
            'Проверка знаний',
            'Пройти один тест',
            'quiz:',
            1,
        ),
        (
            'first-lab',
            'Первое исправление',
            'Выполнить одну лабораторную',
            'lab:',
            1,
        ),
        (
            'first-topic',
            'Полный цикл',
            'Завершить теорию, тест и практику темы',
            'topic:',
            1,
        ),
        (
            'all-labs',
            'Практик',
            'Выполнить все шесть лабораторных',
            'lab:',
            len(LABS),
        ),
        (
            'course',
            'Курс завершён',
            'Завершить весь базовый курс',
            'course:',
            1,
        ),
    ]

    achievements = []

    for code, title, description, prefix, required in rules:
        matching = [
            event
            for event in events
            if event.event_key.startswith(prefix)
        ]

        achievements.append({
            'code': code,
            'title': title,
            'description': description,
            'earned_at': (
                matching[required - 1].created_at
                if len(matching) >= required
                else None
            ),
        })

    done = sum(
        topic[key]
        for topic in topics
        for key in STEPS
    )

    total = len(LABS) * 3

    return {
        'xp': xp,
        'max_xp': (
            len(LABS) * sum(REWARDS.values()) + 200
        ),
        'level': level_info(xp),
        'completed_steps': done,
        'total_steps': total,
        'percent': done * 100 // total,
        'topics': topics,
        'achievements': achievements,
        'events': [
            {
                'key': event.event_key,
                'title': event.title,
                'points': event.points,
                'created_at': event.created_at,
            }
            for event in reversed(events)
        ],
    }


if __name__ == '__main__':
    from app.database import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        ids = list(db.scalars(
            select(User.id)
            .order_by(User.id)
        ))

    added = 0

    for user_id in ids:
        with SessionLocal.begin() as db:
            added += sync_rewards(db, user_id)

    print(
        f'Обработано пользователей: {len(ids)}. '
        f'Добавлено XP: {added}.'
    )
