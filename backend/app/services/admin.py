
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Role, User, UserSession
from app.schemas.admin import (
    AdminUserListResponse,
    AdminUserResponse,
)


ROLE_ADMIN = "admin"


class UserNotFoundError(Exception):
    pass


class LastActiveAdminError(Exception):
    pass


class SelfModificationError(Exception):
    pass


class RoleConfigurationError(Exception):
    pass


class AdminUserService:

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def serialize_user(
        user: User,
        role: str,
    ) -> AdminUserResponse:
        return AdminUserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=role,
            is_active=user.is_active,
            created_at=user.created_at,
        )

    def list_users(
        self,
        search: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> AdminUserListResponse:

        filters = []

        if search and search.strip():
            pattern = f"%{search.strip()}%"

            filters.append(
                (User.email.ilike(pattern))
                | (User.full_name.ilike(pattern))
            )

        if role:
            filters.append(Role.name == role)

        if is_active is not None:
            filters.append(User.is_active.is_(is_active))

        base_query = (
            select(User, Role.name)
            .join(Role, User.role_id == Role.id)
            .where(*filters)
        )

        total = self.db.scalar(
            select(func.count(User.id))
            .select_from(User)
            .join(Role, User.role_id == Role.id)
            .where(*filters)
        ) or 0

        rows = self.db.execute(
            base_query
            .order_by(
                User.created_at.desc(),
                User.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()

        items = [
            self.serialize_user(user, role_name)
            for user, role_name in rows
        ]

        return AdminUserListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_user(
        self,
        user_id: int,
    ) -> AdminUserResponse:

        row = self.db.execute(
            select(User, Role.name)
            .join(Role, User.role_id == Role.id)
            .where(User.id == user_id)
        ).first()

        if row is None:
            raise UserNotFoundError()

        user, role_name = row

        return self.serialize_user(user, role_name)

    def _lock_admin_role(self) -> Role:
        admin_role = self.db.scalar(
            select(Role)
            .where(Role.name == ROLE_ADMIN)
            .with_for_update()
        )

        if admin_role is None:
            raise RoleConfigurationError()

        return admin_role

    def _get_user_for_update(
        self,
        user_id: int,
    ):

        return self.db.execute(
            select(User, Role.name)
            .join(Role, User.role_id == Role.id)
            .where(User.id == user_id)
            .with_for_update(of=User)
        ).first()

    def _count_active_admins(self) -> int:

        return self.db.scalar(
            select(func.count(User.id))
            .join(Role, User.role_id == Role.id)
            .where(
                Role.name == ROLE_ADMIN,
                User.is_active.is_(True),
            )
        ) or 0

    def update_status(
        self,
        user_id: int,
        is_active: bool,
        actor_id: int,
    ) -> AdminUserResponse:

        # Сериализуем изменения административных аккаунтов.
        self._lock_admin_role()
        self._set_audit_actor(actor_id)

        row = self._get_user_for_update(user_id)

        if row is None:
            raise UserNotFoundError()

        user, role_name = row

        if user.id == actor_id and not is_active:
            raise SelfModificationError()

        if (
            user.is_active
            and not is_active
            and role_name == ROLE_ADMIN
        ):
            if self._count_active_admins() <= 1:
                raise LastActiveAdminError()

        user.is_active = is_active

        if not is_active:
            self.db.execute(
                delete(UserSession).where(
                    UserSession.user_id == user.id
                )
            )

        self.db.commit()

        return self.serialize_user(user, role_name)

    def update_role(
        self,
        user_id: int,
        new_role_name: str,
        actor_id: int,
    ) -> AdminUserResponse:

        # Все изменения ролей используют одну блокировку.
        self._lock_admin_role()
        self._set_audit_actor(actor_id)

        row = self._get_user_for_update(user_id)

        if row is None:
            raise UserNotFoundError()

        user, current_role = row

        if user.id == actor_id and current_role != new_role_name:
            raise SelfModificationError()

        new_role = self.db.scalar(
            select(Role).where(
                Role.name == new_role_name
            )
        )

        if new_role is None:
            raise RoleConfigurationError()

        if (
            user.is_active
            and current_role == ROLE_ADMIN
            and new_role_name != ROLE_ADMIN
        ):
            if self._count_active_admins() <= 1:
                raise LastActiveAdminError()

        if current_role != new_role_name:
            user.role_id = new_role.id

            # При изменении полномочий старые сессии отзываются.
            self.db.execute(
                delete(UserSession).where(
                    UserSession.user_id == user.id
                )
            )

        self.db.commit()

        return self.serialize_user(
            user,
            new_role_name,
        )
    
    def _set_audit_actor(self, actor_id: int) -> None:
        self.db.execute(
            select(
                func.set_config(
                    "defendcode.actor_id",
                    str(actor_id),
                    True,
                )
            )
        )

