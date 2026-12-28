from app.services.progress import sync_rewards
from difflib import unified_diff
from threading import BoundedSemaphore
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.dependencies import (
    get_current_user,
    require_browser_request,
)
from app.database import get_db
from app.models import LearningTopic, LabAttempt
from app.schemas.auth import UserResponse
from app.services.lab_content import LABS, LAB_VERSION
from app.services.lab_engine import MAX_SOURCE, grade
from app.services.rate_limit import RateLimitService, WINDOW_SECONDS


router = APIRouter(
    prefix='/practice',
    tags=['Practice'],
)

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[UserResponse, Depends(get_current_user)]

slots = BoundedSemaphore(2)


class Submission(BaseModel):
    model_config = ConfigDict(extra='forbid')

    source: str = Field(
        strict=True,
        min_length=1,
        max_length=MAX_SOURCE,
    )

    @field_validator('source')
    @classmethod
    def validate_source(cls, value):
        if '\x00' in value:
            raise ValueError('Недопустимый символ')

        value.encode('utf-8')
        return value


def get_task(db, slug):
    lab = LABS.get(slug)

    topic = db.scalar(
        select(LearningTopic)
        .where(LearningTopic.slug == slug)
    )

    if lab is None or topic is None:
        raise HTTPException(404, 'Задание не найдено')

    return topic, lab


def card(topic, lab, count, passed):
    return {
        'slug': topic.slug,
        'title': lab.title,
        'topic_title': topic.title,
        'cwe_id': topic.cwe_id,
        'description': lab.description,
        'attempts_count': count or 0,
        'passed': bool(passed),
    }


def attempt_data(attempt, lab):
    return {
        'id': attempt.id,
        'source': attempt.source,
        'passed': attempt.passed,
        'feedback': attempt.feedback,
        'created_at': attempt.created_at,

        'diff': '\n'.join(
            unified_diff(
                attempt.source.splitlines(),
                lab.reference.splitlines(),
                fromfile='Ваше решение',
                tofile='Эталон',
                lineterm='',
            )
        ) if attempt.passed else None,
    }


@router.get('/tasks')
def list_tasks(db: DB, user: CurrentUser):
    stats = (
        select(
            LabAttempt.topic_id,

            func.count().label('count'),

            func.max(
                case(
                    (LabAttempt.passed, 1),
                    else_=0,
                )
            ).label('passed'),
        )
        .where(
            LabAttempt.user_id == user.id,
            LabAttempt.task_version == LAB_VERSION,
        )
        .group_by(LabAttempt.topic_id)
        .subquery()
    )

    rows = db.execute(
        select(
            LearningTopic,
            stats.c.count,
            stats.c.passed,
        )
        .outerjoin(
            stats,
            stats.c.topic_id == LearningTopic.id,
        )
        .where(
            LearningTopic.slug.in_(list(LABS))
        )
        .order_by(LearningTopic.position)
    )

    return [
        card(topic, LABS[topic.slug], count, passed)
        for topic, count, passed in rows
    ]


@router.get('/tasks/{slug}')
def task_detail(
    slug: str,
    db: DB,
    user: CurrentUser,
):
    topic, lab = get_task(db, slug)

    conditions = (
        LabAttempt.user_id == user.id,
        LabAttempt.topic_id == topic.id,
        LabAttempt.task_version == LAB_VERSION,
    )

    count, passed = db.execute(
        select(
            func.count(),
            func.max(
                case(
                    (LabAttempt.passed, 1),
                    else_=0,
                )
            ),
        ).where(*conditions)
    ).one()

    attempts = db.scalars(
        select(LabAttempt)
        .where(*conditions)
        .order_by(LabAttempt.id.desc())
        .limit(20)
    )

    return {
        **card(topic, lab, count, passed),

        'starter': lab.starter,
        'hint': lab.hint,
        'reference': lab.reference if passed else None,

        'attempts': [
            attempt_data(attempt, lab)
            for attempt in attempts
        ],
    }


@router.post(
    '/tasks/{slug}/attempts',
    status_code=201,
    dependencies=[Depends(require_browser_request)],
)
def submit(
    slug: str,
    data: Submission,
    db: DB,
    user: CurrentUser,
):
    topic, lab = get_task(db, slug)

    allowed = RateLimitService(db).consume(
        'lab_user',
        str(user.id),
        6,
    )

    db.commit()

    if not allowed:
        raise HTTPException(
            429,
            'Слишком частая проверка решений.',
            headers={
                'Retry-After': str(WINDOW_SECONDS)
            },
        )

    if not slots.acquire(blocking=False):
        raise HTTPException(
            503,
            'Проверка занята. Повторите позже.',
        )

    try:
        feedback = grade(lab, data.source)
    finally:
        slots.release()

    passed = all(
        item['passed'] for item in feedback
    )

    attempt = LabAttempt(
        user_id=user.id,
        topic_id=topic.id,
        task_version=LAB_VERSION,
        source=data.source,
        passed=passed,
        feedback=feedback,
    )

    db.add(attempt)
    sync_rewards(db, user.id)
    db.commit()
    db.refresh(attempt)

    return {
        'attempt': attempt_data(attempt, lab),
        'reference': lab.reference if passed else None,
    }
