# assignment-archive-v1
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.routers.groups import WRITE
from app.schemas.auth import UserResponse
from app.schemas.assignments import (
    AssignmentCreate,
    AssignmentList,
    AssignmentResults,
)
from app.services.assignments import AssignmentService


router = APIRouter(
    prefix='/groups',
    tags=['Assignments'],
)

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[UserResponse, Depends(get_current_user)]
ID = Annotated[int, Path(gt=0)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get(
    '/{group_id}/assignments',
    response_model=AssignmentList,
)
def list_assignments(
    group_id: ID,
    db: DB,
    user: CurrentUser,
    response: Response,
    limit: Limit = 20,
    offset: Offset = 0,
    view: Annotated[str, Query(pattern='^(active|cancelled)$')] = 'active',
):
    response.headers['Cache-Control'] = 'no-store'

    return AssignmentService(db, user).list(
        group_id, limit, offset, view,
    )


@router.post(
    '/{group_id}/assignments',
    status_code=201,
    dependencies=WRITE,
)
def create_assignment(
    group_id: ID,
    data: AssignmentCreate,
    db: DB,
    user: CurrentUser,
):
    AssignmentService(db, user).create(group_id, data)

    return {'detail': 'Задание назначено'}


@router.post(
    '/{group_id}/assignments/{assignment_id}/cancel',
    status_code=204,
    dependencies=WRITE,
)
def cancel_assignment(
    group_id: ID,
    assignment_id: ID,
    db: DB,
    user: CurrentUser,
):
    AssignmentService(db, user).cancel(
        group_id, assignment_id,
    )

    return Response(status_code=204)


@router.get(
    '/{group_id}/assignments/{assignment_id}/results',
    response_model=AssignmentResults,
)
def assignment_results(
    group_id: ID,
    assignment_id: ID,
    db: DB,
    user: CurrentUser,
    response: Response,
    limit: Limit = 20,
    offset: Offset = 0,
):
    response.headers['Cache-Control'] = 'no-store'

    return AssignmentService(db, user).results(
        group_id, assignment_id, limit, offset,
    )
