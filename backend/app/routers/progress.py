from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.auth import UserResponse
from app.services.progress import get_progress


router = APIRouter(
    prefix='/progress',
    tags=['Progress'],
)


@router.get('')
def my_progress(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[UserResponse, Depends(get_current_user)],
):
    return get_progress(db, user.id)
