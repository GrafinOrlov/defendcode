
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.permissions import (
    ROLE_ADMIN,
    require_roles,
)
from app.schemas.auth import UserResponse


router = APIRouter(
    prefix="/admin",
    tags=["Administration"],
)


@router.get(
    "/profile",
    response_model=UserResponse,
)
def admin_profile(
    current_user: Annotated[
        UserResponse,
        Depends(require_roles(ROLE_ADMIN)),
    ],
):
    return current_user
