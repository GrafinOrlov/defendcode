
import logging
import os
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from sqlalchemy.orm import Session

from app.core.dependencies import (
    SESSION_COOKIE_NAME,
    get_current_user,
    require_browser_request,
)
from app.database import get_db
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    UserResponse,
)
from app.services.auth import (
    AuthService,
    EmailAlreadyExistsError,
    RoleConfigurationError,
)
from app.services.sessions import (
    SESSION_LIFETIME,
    InvalidCredentialsError,
    SessionService,
)
from app.services.rate_limit import (
    RateLimitExceededError,
    RateLimitService,
    WINDOW_SECONDS,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)

COOKIE_PATH = "/api/v1"

COOKIE_SECURE = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower()
    == "true"
)


def get_client_ip(request: Request) -> str:
    if request.client is None:
        return "unknown"

    return request.client.host


def rate_limit_response() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            "Слишком много запросов. "
            "Повторите попытку через минуту."
        ),
        headers={
            "Retry-After": str(WINDOW_SECONDS),
        },
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    data: RegisterRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        RateLimitService(db).check_registration(
            get_client_ip(request)
        )

    except RateLimitExceededError:
        raise rate_limit_response()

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


@router.post(
    "/login",
    response_model=UserResponse,
    dependencies=[Depends(require_browser_request)],
)
def login(
    data: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        RateLimitService(db).check_login(
            email=data.email,
            ip_address=get_client_ip(request),
        )

    except RateLimitExceededError:
        raise rate_limit_response()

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
