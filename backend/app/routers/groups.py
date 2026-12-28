from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
)
from sqlalchemy.orm import Session

from app.core.dependencies import (
    get_current_user,
    require_browser_request,
)
from app.database import get_db
from app.schemas.auth import UserResponse
from app.schemas.groups import (
    GroupCreate,
    GroupJoin,
    GroupList,
    GroupView,
    InviteResult,
    JoinResult,
    MemberList,
)
from app.services.groups import GroupService
from app.services.rate_limit import (
    RateLimitService,
    WINDOW_SECONDS,
)


router = APIRouter(
    prefix='/groups',
    tags=['Study Groups'],
)

DB = Annotated[Session, Depends(get_db)]

CurrentUser = Annotated[
    UserResponse,
    Depends(get_current_user),
]


def write_limit(db: DB, user: CurrentUser):
    allowed = RateLimitService(db).consume(
        'group_user',
        str(user.id),
        10,
    )

    db.commit()

    if not allowed:
        raise HTTPException(
            429,
            'Слишком частые изменения групп. '
            'Повторите через минуту.',
            headers={
                'Retry-After': str(WINDOW_SECONDS),
            },
        )


WRITE = [
    Depends(require_browser_request),
    Depends(write_limit),
]


@router.get('', response_model=GroupList)
def my_groups(
    db: DB,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return GroupService(db, user).list(limit, offset)


@router.post(
    '',
    response_model=GroupView,
    status_code=201,
    dependencies=WRITE,
)
def create_group(
    data: GroupCreate,
    db: DB,
    user: CurrentUser,
):
    return GroupService(db, user).create(data.name)


@router.post(
    '/join',
    response_model=JoinResult,
    dependencies=WRITE,
)
def join_group(
    data: GroupJoin,
    db: DB,
    user: CurrentUser,
):
    return GroupService(db, user).join(data.code)


@router.get(
    '/{group_id}/members',
    response_model=MemberList,
)
def group_members(
    group_id: int,
    db: DB,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return GroupService(db, user).members(
        group_id,
        limit,
        offset,
    )


@router.post(
    '/{group_id}/invite',
    response_model=InviteResult,
    dependencies=WRITE,
)
def rotate_invite(
    group_id: int,
    db: DB,
    user: CurrentUser,
):
    return GroupService(db, user).rotate(group_id)


@router.delete(
    '/{group_id}/membership',
    status_code=204,
    dependencies=WRITE,
)
def leave_group(
    group_id: int,
    db: DB,
    user: CurrentUser,
):
    GroupService(db, user).leave(group_id)

    return Response(status_code=204)