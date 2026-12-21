
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Role, User
from app.schemas.auth import RegisterRequest, UserResponse


class EmailAlreadyExistsError(Exception):
    pass


class RoleConfigurationError(Exception):
    pass


class AuthService:
    def __init__(self, db: Session):
        self.db = db

    def register(self, data: RegisterRequest) -> UserResponse:
        existing_user = self.db.scalar(
            select(User).where(User.email == data.email)
        )

        if existing_user is not None:
            raise EmailAlreadyExistsError()

        role = self.db.scalar(
            select(Role).where(Role.name == "student")
        )

        if role is None:
            raise RoleConfigurationError(
                "Student role is not configured"
            )

        user = User(
            email=data.email,
            full_name=data.full_name,
            password_hash=hash_password(data.password),
            role_id=role.id,
        )

        try:
            self.db.add(user)
            self.db.commit()

        except IntegrityError as exc:
            self.db.rollback()

            constraint = getattr(
                getattr(exc.orig, "diag", None),
                "constraint_name",
                None,
            )

            if constraint == "users_email_key":
                raise EmailAlreadyExistsError() from exc

            raise

        self.db.refresh(user)

        return UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=role.name,
            is_active=user.is_active,
        )
