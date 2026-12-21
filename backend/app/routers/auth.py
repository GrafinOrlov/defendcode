
import logging
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

import os

from fastapi import Request, Response

from app.core.dependencies import (
    SESSION_COOKIE_NAME,
    get_current_user,
    require_browser_request,
)
from app.schemas.auth import LoginRequest
from app.services.sessions import (
    SESSION_LIFETIME,
    InvalidCredentialsError,
    SessionService,
)

from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.auth import RegisterRequest, UserResponse
from app.services.auth import (
    AuthService,
    EmailAlreadyExistsError,
    RoleConfigurationError,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    data: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
):
    service = AuthService(db)

    try:
        return service.register(data)

    except EmailAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Пользователь с таким email уже существует",
        )

    except RoleConfigurationError:
        logger.exception("Role configuration error")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Регистрация временно недоступна",
        )


COOKIE_PATH = "/api/v1"

COOKIE_SECURE = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower()
    == "true"
)


@router.post(
    "/login",
    response_model=UserResponse,
    dependencies=[Depends(require_browser_request)],
)
def login(
    data: LoginRequest,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        user, token = SessionService(db).login(data)

    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный email или пароль",
        )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=int(
            SESSION_LIFETIME.total_seconds()
        ),
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
        path=COOKIE_PATH,
    )

    return user


@router.get(
    "/me",
    response_model=UserResponse,
)
def me(
    user: Annotated[
        UserResponse,
        Depends(get_current_user),
    ],
):
    return user


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_browser_request)],
)
def logout(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    token = request.cookies.get(
        SESSION_COOKIE_NAME
    )

    if token:
        SessionService(db).logout(token)

    response = Response(
        status_code=status.HTTP_204_NO_CONTENT
    )

    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
    )

    return response
