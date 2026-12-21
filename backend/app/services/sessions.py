
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    verify_password,
)
from app.models import AuditLog, Role, User, UserSession
from app.schemas.auth import LoginRequest, UserResponse


SESSION_LIFETIME = timedelta(hours=24)

DUMMY_PASSWORD_HASH = hash_password(
    generate_session_token()
)


class InvalidCredentialsError(Exception):
    pass


class SessionService:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def serialize_user(
        user: User,
        role: str,
    ) -> UserResponse:
        return UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=role,
            is_active=user.is_active,
        )

    def _record_login_failure(
        self,
        target_user_id: int | None = None,
    ) -> None:
        self.db.add(
            AuditLog(
                actor_id=None,
                target_user_id=target_user_id,
                action="auth.login_failed",
                source="application",
            )
        )

        self.db.commit()

    def login(
        self,
        data: LoginRequest,
    ) -> tuple[UserResponse, str]:

        row = self.db.execute(
            select(User, Role.name)
            .join(Role, User.role_id == Role.id)
            .where(User.email == data.email)
        ).first()

        if row is None:
            verify_password(
                data.password,
                DUMMY_PASSWORD_HASH,
            )

            self._record_login_failure()

            raise InvalidCredentialsError()

        user, role = row

        valid_password = verify_password(
            data.password,
            user.password_hash,
        )

        if not valid_password or not user.is_active:
            self._record_login_failure(user.id)

            raise InvalidCredentialsError()

        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(
                data.password
            )

        token = generate_session_token()

        session = UserSession(
            user_id=user.id,
            token_hash=hash_session_token(token),
            expires_at=(
                datetime.now(timezone.utc)
                + SESSION_LIFETIME
            ),
        )

        self.db.add(session)

        self.db.add(
            AuditLog(
                actor_id=user.id,
                target_user_id=user.id,
                action="auth.login",
                source="application",
            )
        )

        self.db.commit()

        return self.serialize_user(user, role), token

    def get_user(
        self,
        token: str,
    ) -> UserResponse | None:

        row = self.db.execute(
            select(User, Role.name)
            .join(Role, User.role_id == Role.id)
            .join(
                UserSession,
                UserSession.user_id == User.id,
            )
            .where(
                UserSession.token_hash
                == hash_session_token(token),
                UserSession.expires_at
                > datetime.now(timezone.utc),
                User.is_active.is_(True),
            )
        ).first()

        if row is None:
            return None

        user, role = row

        return self.serialize_user(user, role)

    def logout(self, token: str) -> None:
        user_id = self.db.execute(
            delete(UserSession)
            .where(
                UserSession.token_hash
                == hash_session_token(token)
            )
            .returning(UserSession.user_id)
        ).scalar_one_or_none()

        if user_id is not None:
            self.db.add(
                AuditLog(
                    actor_id=user_id,
                    target_user_id=user_id,
                    action="auth.logout",
                    source="application",
                )
            )

        self.db.commit()
