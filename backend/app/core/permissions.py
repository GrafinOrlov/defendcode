
from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.core.dependencies import get_current_user
from app.schemas.auth import UserResponse


ROLE_STUDENT = "student"
ROLE_TEACHER = "teacher"
ROLE_ADMIN = "admin"


def require_roles(*allowed_roles: str):

    if not allowed_roles:
        raise ValueError("At least one role must be specified")

    def role_checker(
        current_user: Annotated[
            UserResponse,
            Depends(get_current_user),
        ],
    ) -> UserResponse:

        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Недостаточно прав для выполнения операции",
            )

        return current_user

    return role_checker
