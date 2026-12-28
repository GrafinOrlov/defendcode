from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models import (
    CweRelation,
    LabAttempt,
    LearningTopic,
    QuizAttempt,
    TheoryCompletion,
)
from app.schemas.auth import UserResponse
from app.services.cwe_graph import build_adjacency
from app.services.lab_content import LAB_VERSION
from app.services.progress import topic_states
from app.services.recommendations import (
    AttemptStats,
    TopicProgress,
    lab_counts,
    recommend,
)


router = APIRouter(
    prefix='/recommendations',
    tags=['Recommendations'],
)

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[UserResponse, Depends(get_current_user)]


def latest_attempts(db: Session, model, user_id: int, *conditions):
    ranked = (
        select(
            model.id,
            func.row_number().over(
                partition_by=model.topic_id,
                order_by=(model.created_at.desc(), model.id.desc()),
            ).label('position'),
        )
        .where(model.user_id == user_id, *conditions)
        .subquery()
    )

    return {
        attempt.topic_id: attempt
        for attempt in db.scalars(
            select(model)
            .join(ranked, model.id == ranked.c.id)
            .where(ranked.c.position == 1, model.user_id == user_id)
        )
    }


def recommendations_for_user(db: Session, user_id: int):
    states = topic_states(db, user_id)

    cwe_ids = dict(db.execute(
        select(LearningTopic.id, LearningTopic.cwe_id)
    ).all())

    quizzes = latest_attempts(db, QuizAttempt, user_id)
    labs = latest_attempts(
        db, LabAttempt, user_id,
        LabAttempt.task_version == LAB_VERSION,
    )

    topics = []

    for state in states:
        quiz = quizzes.get(state['id'])
        lab = labs.get(state['id'])
        quiz_stats = None
        lab_stats = None

        if quiz is not None:
            quiz_stats = AttemptStats(
                created_at=quiz.created_at,
                passed=quiz.passed,
                errors=quiz.total_questions - quiz.correct_answers,
                total=quiz.total_questions,
            )

        if lab is not None:
            errors, total = lab_counts(lab.feedback)
            lab_stats = AttemptStats(
                created_at=lab.created_at,
                passed=lab.passed,
                errors=errors,
                total=total,
            )

        topics.append(TopicProgress(
            **state,
            cwe_id=cwe_ids[state['id']],
            quiz=quiz_stats,
            lab=lab_stats,
        ))

    recent_theory_id = db.scalar(
        select(TheoryCompletion.topic_id)
        .where(
            TheoryCompletion.user_id == user_id,
            TheoryCompletion.topic_id.in_([t.id for t in topics]),
        )
        .order_by(
            TheoryCompletion.completed_at.desc(),
            TheoryCompletion.topic_id.desc(),
        )
        .limit(1)
    )

    edges = db.execute(select(
        CweRelation.source_id,
        CweRelation.target_id,
    ))

    return recommend(
        topics,
        build_adjacency(edges),
        recent_theory_id,
    )


@router.get('')
def get_recommendations(db: DB, user: CurrentUser):
    return recommendations_for_user(db, user.id)
