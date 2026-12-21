
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.core.permissions import ROLE_ADMIN, require_roles
from app.database import get_db
from app.schemas.auth import UserResponse
from app.schemas.audit import AuditLogListResponse
from app.services.audit import AuditService


router = APIRouter(
    prefix="/admin/audit",
    tags=["Audit"],
)


@router.get(
    "",
    response_model=AuditLogListResponse,
)
def list_audit_logs(
    current_user: Annotated[
        UserResponse,
        Depends(require_roles(ROLE_ADMIN)),
    ],
    db: Annotated[Session, Depends(get_db)],
    action: str | None = Query(
        default=None,
        max_length=50,
    ),
    actor_id: int | None = Query(
        default=None,
        ge=1,
    ),
    target_user_id: int | None = Query(
        default=None,
        ge=1,
    ),
    source: Literal[
        "database", "application"
    ] | None = None,
    date_from: AwareDatetime | None = None,
    date_to: AwareDatetime | None = None,
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
):
    if (
        date_from is not None
        and date_to is not None
        and date_from > date_to
    ):
        raise HTTPException(
            status_code=422,
            detail="Некорректный интервал дат",
        )

    return AuditService(db).list_logs(
        action=action,
        actor_id=actor_id,
        target_user_id=target_user_id,
        source=source,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
