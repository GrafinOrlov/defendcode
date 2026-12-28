from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
)
from sqlalchemy.orm import Session

from app.core.dependencies import require_browser_request
from app.core.permissions import require_roles
from app.database import get_db
from app.models import AuditLog
from app.schemas.auth import UserResponse
from app.services.moodle import (
    MoodleCheck,
    MoodleClient,
    MoodleError,
    read_config,
)
from app.services.rate_limit import (
    RateLimitService,
    WINDOW_SECONDS,
)


router = APIRouter(
    prefix='/integrations/moodle',
    tags=['Moodle'],
)

DB = Annotated[Session, Depends(get_db)]

Admin = Annotated[
    UserResponse,
    Depends(require_roles('admin')),
]


def check_quota(db: DB, user: Admin):
    allowed = RateLimitService(db).consume(
        'moodle_check',
        str(user.id),
        5,
    )

    db.commit()

    if not allowed:
        raise HTTPException(
            429,
            'Не более пяти проверок Moodle в минуту.',
            headers={
                'Retry-After': str(WINDOW_SECONDS),
            },
        )


@router.get('')
def configuration(
    user: Admin,
    response: Response,
):
    response.headers['Cache-Control'] = 'no-store'

    try:
        config = read_config()

    except MoodleError as exc:
        return {
            'state': 'invalid',
            'url': None,
            'message': str(exc),
        }

    return {
        'state': (
            'configured'
            if config
            else 'not_configured'
        ),
        'url': config.url if config else None,
        'message': (
            'Настройки заданы. Связь ещё нужно проверить.'
            if config
            else 'Moodle пока не настроен. '
                 'Нужны адрес и серверный токен.'
        ),
    }


@router.post(
    '/check',
    response_model=MoodleCheck,
    dependencies=[
        Depends(require_browser_request),
        Depends(check_quota),
    ],
)
def check_connection(
    db: DB,
    user: Admin,
    response: Response,
):
    response.headers['Cache-Control'] = 'no-store'

    try:
        config = read_config()

        if config is None:
            raise MoodleError(
                'not_configured',
                'Moodle пока не настроен.',
                503,
            )

        result = MoodleClient(config).check()

    except MoodleError as exc:
        db.add(AuditLog(
            actor_id=user.id,
            action='moodle.connection_checked',
            source='application',
            new_value={
                'result': 'failed',
                'code': exc.code,
            },
        ))

        db.commit()

        raise HTTPException(
            exc.status,
            str(exc),
        ) from None

    db.add(AuditLog(
        actor_id=user.id,
        action='moodle.connection_checked',
        source='application',
        new_value={
            'result': 'success',
            'courses': len(result.courses),
        },
    ))

    db.commit()

    return result
