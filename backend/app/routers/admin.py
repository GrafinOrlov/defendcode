
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_browser_request
from app.core.permissions import ROLE_ADMIN, require_roles
from app.database import get_db
from app.schemas.auth import UserResponse
from app.schemas.admin import (
    AdminUserListResponse,
    AdminUserResponse,
    RoleName,
    UserRoleUpdateRequest,
    UserStatusUpdateRequest,
)
from app.services.admin import (
    AdminUserService,
    LastActiveAdminError,
    RoleConfigurationError,
    SelfModificationError,
    UserNotFoundError,
)


router = APIRouter(
    prefix="/admin",
    tags=["Administration"],
)


AdminUser = Annotated[
    UserResponse,
    Depends(require_roles(ROLE_ADMIN)),
]

DatabaseSession = Annotated[
    Session,
    Depends(get_db),
]


@router.get(
    "/profile",
    response_model=UserResponse,
)
def admin_profile(
    current_user: AdminUser,
):
    return current_user


@router.get(
    "/users",
    response_model=AdminUserListResponse,
)
def list_users(
    current_user: AdminUser,
    db: DatabaseSession,
    search: str | None = Query(
        default=None,
        max_length=100,
    ),
    role: RoleName | None = None,
    is_active: bool | None = None,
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
    return AdminUserService(db).list_users(
        search=search,
        role=role,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/users/{user_id}",
    response_model=AdminUserResponse,
)
def get_user(
    user_id: int,
    current_user: AdminUser,
    db: DatabaseSession,
):
    try:
        return AdminUserService(db).get_user(user_id)

    except UserNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Пользователь не найден",
        )


@router.patch(
    "/users/{user_id}/status",
    response_model=AdminUserResponse,
    dependencies=[Depends(require_browser_request)],
)
def update_user_status(
    user_id: int,
    data: UserStatusUpdateRequest,
    current_user: AdminUser,
    db: DatabaseSession,
):
    try:
        return AdminUserService(db).update_status(
            user_id=user_id,
            is_active=data.is_active,
            actor_id=current_user.id,
        )

    except UserNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Пользователь не найден",
        )

    except SelfModificationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Нельзя заблокировать собственную учётную запись",
        )

    except LastActiveAdminError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Нельзя заблокировать последнего активного администратора",
        )

    except RoleConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Конфигурация ролей недоступна",
        )


@router.patch(
    "/users/{user_id}/role",
    response_model=AdminUserResponse,
    dependencies=[Depends(require_browser_request)],
)
def update_user_role(
    user_id: int,
    data: UserRoleUpdateRequest,
    current_user: AdminUser,
    db: DatabaseSession,
):
    try:
        return AdminUserService(db).update_role(
            user_id=user_id,
            new_role_name=data.role,
            actor_id=current_user.id,
        )

    except UserNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Пользователь не найден",
        )

    except SelfModificationError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Нельзя изменять собственную роль",
        )

    except LastActiveAdminError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Нельзя лишить систему последнего активного администратора",
        )

    except RoleConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Конфигурация ролей недоступна",
        )
