from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)
from sqlalchemy.orm import Session

from app.core.dependencies import (
    get_current_user,
    require_browser_request,
)
from app.database import get_db
from app.schemas.auth import UserResponse
from app.schemas.learning import (
    AttemptResponse,
    QuestionResponse,
    QuizResponse,
    QuizSubmission,
    TheoryCompletionResponse,
    TopicCard,
    TopicDetail,
)
from app.services.learning import (
    LearningError,
    LearningService,
)
from app.services.rate_limit import (
    RateLimitService,
    WINDOW_SECONDS,
)


router = APIRouter(
    prefix="/learning",
    tags=["Learning"],
)

DB = Annotated[
    Session,
    Depends(get_db),
]

CurrentUser = Annotated[
    UserResponse,
    Depends(get_current_user),
]


@router.get(
    "/topics",
    response_model=list[TopicCard],
)
def list_topics(
    db: DB,
    user: CurrentUser,
):
    return LearningService(db).list_topics(user.id)


@router.get(
    "/topics/{slug}",
    response_model=TopicDetail,
)
def topic_detail(
    slug: str,
    db: DB,
    user: CurrentUser,
):
    return LearningService(db).topic_detail(
        slug,
        user.id,
    )


@router.get(
    "/topics/{slug}/quiz",
    response_model=QuizResponse,
)
def get_quiz(
    slug: str,
    db: DB,
    user: CurrentUser,
):
    service = LearningService(db)
    topic = service.get_topic(slug)
    questions = service.questions(topic.id)

    if not questions:
        raise LearningError(
            "Тест пока не подготовлен",
            409,
        )

    return QuizResponse(
        topic_id=topic.id,
        passing_score=topic.passing_score,
        questions=[
            QuestionResponse.model_validate(question)
            for question in questions
        ],
    )


@router.post(
    "/topics/{slug}/attempts",
    response_model=AttemptResponse,
    status_code=201,
    dependencies=[
        Depends(require_browser_request)
    ],
)
def submit_quiz(
    slug: str,
    data: QuizSubmission,
    db: DB,
    user: CurrentUser,
):
    allowed = RateLimitService(db).consume(
        "quiz_user",
        str(user.id),
        10,
    )

    db.commit()

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=(
                "Слишком частая отправка теста. "
                "Повторите попытку через минуту."
            ),
            headers={
                "Retry-After": str(WINDOW_SECONDS),
            },
        )

    return LearningService(db).submit(
        slug,
        user.id,
        data,
    )


@router.get(
    "/topics/{slug}/attempts",
    response_model=list[AttemptResponse],
)
def list_attempts(
    slug: str,
    db: DB,
    user: CurrentUser,
    limit: Annotated[
        int,
        Query(ge=1, le=50),
    ] = 20,
    offset: Annotated[
        int,
        Query(ge=0, le=100_000),
    ] = 0,
):
    return LearningService(db).attempts(
        slug,
        user.id,
        limit,
        offset,
    )


@router.post(
    "/topics/{slug}/theory/complete",
    response_model=TheoryCompletionResponse,
    dependencies=[
        Depends(require_browser_request)
    ],
)
def complete_theory(
    slug: str,
    db: DB,
    user: CurrentUser,
):
    return LearningService(db).complete_theory(
        slug,
        user.id,
    )