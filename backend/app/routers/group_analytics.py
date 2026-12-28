from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.auth import UserResponse
from app.schemas.group_analytics import GroupAnalytics
from app.services.group_analytics import build_report, make_csv


router = APIRouter(
    prefix='/groups',
    tags=['Group Analytics'],
)

DB = Annotated[Session, Depends(get_db)]

CurrentUser = Annotated[
    UserResponse,
    Depends(get_current_user),
]

ID = Annotated[
    int,
    Path(gt=0, le=2147483647),
]


class CsvResponse(Response):
    media_type = 'text/csv'


@router.get(
    '/{group_id}/analytics',
    response_model=GroupAnalytics,
)
def group_analytics(
    group_id: ID,
    db: DB,
    user: CurrentUser,
    response: Response,
):
    response.headers['Cache-Control'] = 'no-store'

    report = build_report(db, user, group_id)

    # В JSON только агрегаты, без имён и email участников.
    del report['rows']

    return report


@router.get(
    '/{group_id}/results.csv',
    response_class=CsvResponse,
)
def export_results(
    group_id: ID,
    db: DB,
    user: CurrentUser,
):
    return CsvResponse(
        content=make_csv(
            build_report(db, user, group_id)
        ),
        headers={
            'Content-Disposition': (
                f'attachment; filename="group-{group_id}-results.csv"'
            ),
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )
