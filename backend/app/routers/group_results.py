from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.auth import UserResponse
from app.schemas.group_results import GroupResults, StudentDetails
from app.services.group_results import GroupResultsService


router = APIRouter(prefix='/groups', tags=['Group Results'])

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[UserResponse, Depends(get_current_user)]
PositiveId = Annotated[int, Path(gt=0)]


@router.get('/{group_id}/results', response_model=GroupResults)
def group_results(
    group_id: PositiveId,
    response: Response,
    db: DB,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    response.headers['Cache-Control'] = 'no-store'
    return GroupResultsService(db, user).overview(group_id, limit, offset)


@router.get('/{group_id}/results/{student_id}', response_model=StudentDetails)
def student_results(
    group_id: PositiveId,
    student_id: PositiveId,
    response: Response,
    db: DB,
    user: CurrentUser,
):
    response.headers['Cache-Control'] = 'no-store'
    return GroupResultsService(db, user).student(group_id, student_id)
