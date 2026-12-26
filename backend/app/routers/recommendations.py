from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.models import CweRelation, QuizAttempt, TheoryCompletion
from app.schemas.auth import UserResponse
from app.services.cwe_graph import build_adjacency
from app.services.learning import LearningService
from app.services.recommendations import (
    AttemptStats,
    TopicProgress,
    recommend,
)


router = APIRouter(
    prefix="/recommendations",
    tags=["Recommendations"],
)

DB = Annotated[Session, Depends(get_db)]

CurrentUser = Annotated[
    UserResponse,
    Depends(get_current_user),
]


@router.get("")
def get_recommendations(db: DB, user: CurrentUser):
    cards = LearningService(db).list_topics(user.id)

    latest_ids = (
        select(
            func.max(QuizAttempt.id).label("id")
        )
        .where(QuizAttempt.user_id == user.id)
        .group_by(QuizAttempt.topic_id)
        .subquery()
    )

    rows = db.execute(
        select(
            QuizAttempt.topic_id,
            QuizAttempt.id,
            QuizAttempt.score,
            QuizAttempt.correct_answers,
            QuizAttempt.total_questions,
            QuizAttempt.passed,
        )
        .join(
            latest_ids,
            QuizAttempt.id == latest_ids.c.id,
        )
        .where(QuizAttempt.user_id == user.id)
    )

    attempts = {
        topic_id: AttemptStats(
            id, score, correct, total, passed
        )
        for topic_id, id, score, correct, total, passed
        in rows
    }

    recent_theory_id = db.scalar(
        select(TheoryCompletion.topic_id)
        .where(
            TheoryCompletion.user_id == user.id
        )
        .order_by(
            TheoryCompletion.completed_at.desc(),
            TheoryCompletion.topic_id.desc(),
        )
        .limit(1)
    )

    edges = db.execute(
        select(
            CweRelation.source_id,
            CweRelation.target_id,
        )
    )

    topics = [
        TopicProgress(
            id=card.id,
            slug=card.slug,
            title=card.title,
            cwe_id=card.cwe_id,

            theory_completed=card.theory_completed,
            quiz_passed=card.quiz_passed,

            last_attempt=attempts.get(card.id),
        )
        for card in cards
    ]

    return recommend(
        topics,
        build_adjacency(edges),
        recent_theory_id,
    )
