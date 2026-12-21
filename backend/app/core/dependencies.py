
from typing import Annotated

from fastapi import (
    Depends,
    HTTPException,
    Request,
    status,
)
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.auth import UserResponse
from app.services.sessions import SessionService


SESSION_COOKIE_NAME = "defendcode_session"


def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:

    token = request.cookies.get(
        SESSION_COOKIE_NAME
    )

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Необходима авторизация",
        )

    user = SessionService(db).get_user(token)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Сессия недействительна",
        )

    return user


def require_browser_request(request: Request) -> None:
    if request.headers.get("X-DefendCode-Request") != "1":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Недопустимый запрос",
        )
