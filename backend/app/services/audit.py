
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog
from app.schemas.audit import (
    AuditLogListResponse,
    AuditLogResponse,
)


class AuditService:
    def __init__(self, db: Session):
        self.db = db

    def list_logs(
        self,
        action: str | None = None,
        actor_id: int | None = None,
        target_user_id: int | None = None,
        source: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> AuditLogListResponse:

        filters = []

        if action is not None:
            filters.append(AuditLog.action == action)

        if actor_id is not None:
            filters.append(AuditLog.actor_id == actor_id)

        if target_user_id is not None:
            filters.append(
                AuditLog.target_user_id == target_user_id
            )

        if source is not None:
            filters.append(AuditLog.source == source)

        if date_from is not None:
            filters.append(AuditLog.created_at >= date_from)

        if date_to is not None:
            filters.append(AuditLog.created_at <= date_to)

        total = self.db.scalar(
            select(func.count(AuditLog.id))
            .where(*filters)
        ) or 0

        rows = self.db.scalars(
            select(AuditLog)
            .where(*filters)
            .order_by(
                AuditLog.created_at.desc(),
                AuditLog.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()

        return AuditLogListResponse(
            items=[
                AuditLogResponse.model_validate(row)
                for row in rows
            ],
            total=total,
            limit=limit,
            offset=offset,
        )
