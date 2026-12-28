from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Path,
    Query,
    Response,
)

from app.core.dependencies import require_browser_request
from app.routers.moodle import Admin, DB, check_quota
from app.schemas.moodle_links import (
    LinkDelete,
    LinksPage,
    LinkSave,
)
from app.services.moodle_links import MoodleLinkService


router = APIRouter(
    prefix='/integrations/moodle',
    tags=['Moodle Links'],
)

ID = Annotated[
    int,
    Path(gt=0, le=2147483647),
]


@router.get(
    '/group-links',
    response_model=LinksPage,
)
def group_links(
    db: DB,
    user: Admin,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    response.headers['Cache-Control'] = 'no-store'

    return MoodleLinkService(db, user).list(
        limit,
        offset,
    )


@router.put(
    '/group-links/{group_id}',
    status_code=204,
    dependencies=[
        Depends(require_browser_request),
        Depends(check_quota),
    ],
)
def save_link(
    group_id: ID,
    data: LinkSave,
    db: DB,
    user: Admin,
):
    MoodleLinkService(db, user).save(group_id, data)
    return Response(status_code=204)


@router.post(
    '/group-links/{group_id}/remove',
    status_code=204,
    dependencies=[
        Depends(require_browser_request),
        Depends(check_quota),
    ],
)
def remove_link(
    group_id: ID,
    data: LinkDelete,
    db: DB,
    user: Admin,
):
    MoodleLinkService(db, user).remove(
        group_id,
        data.expected_revision,
    )

    return Response(status_code=204)
