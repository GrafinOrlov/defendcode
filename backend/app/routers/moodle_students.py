from fastapi import APIRouter, Depends, Response

from app.core.dependencies import require_browser_request
from app.routers.moodle import Admin, DB, check_quota
from app.routers.moodle_links import ID
from app.schemas.moodle_students import (
    CourseVersion,
    RemoteMember,
    StudentLinkDelete,
    StudentLinksView,
    StudentLinkSave,
)
from app.services.moodle_students import StudentLinkService


router = APIRouter(
    prefix='/integrations/moodle/group-links',
    tags=['Moodle Students'],
)

WRITE = [
    Depends(require_browser_request),
    Depends(check_quota),
]


@router.get(
    '/{group_id}/students',
    response_model=StudentLinksView,
)
def students(
    group_id: ID,
    db: DB,
    user: Admin,
    response: Response,
):
    response.headers['Cache-Control'] = 'no-store'
    return StudentLinkService(db, user).list(group_id)


@router.post(
    '/{group_id}/students/candidates',
    response_model=list[RemoteMember],
    dependencies=WRITE,
)
def candidates(
    group_id: ID,
    data: CourseVersion,
    db: DB,
    user: Admin,
    response: Response,
):
    response.headers['Cache-Control'] = 'no-store'

    return StudentLinkService(db, user).candidates(
        group_id,
        data.course_revision,
    )


@router.put(
    '/{group_id}/students/{user_id}',
    status_code=204,
    dependencies=WRITE,
)
def save(
    group_id: ID,
    user_id: ID,
    data: StudentLinkSave,
    db: DB,
    user: Admin,
):
    StudentLinkService(db, user).save(
        group_id,
        user_id,
        data,
    )

    return Response(status_code=204)


@router.post(
    '/{group_id}/students/{user_id}/remove',
    status_code=204,
    dependencies=WRITE,
)
def remove(
    group_id: ID,
    user_id: ID,
    data: StudentLinkDelete,
    db: DB,
    user: Admin,
):
    StudentLinkService(db, user).remove(
        group_id,
        user_id,
        data,
    )

    return Response(status_code=204)
