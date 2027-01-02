from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.moodle_links import Revision


class CourseVersion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    course_revision: Revision


class StudentLinkSave(CourseVersion):
    moodle_user_id: int = Field(
        strict=True,
        gt=0,
        le=9007199254740991,
    )
    expected_revision: Revision | None


class StudentLinkDelete(CourseVersion):
    expected_revision: Revision


class RemoteMember(BaseModel):
    id: int = Field(
        strict=True,
        gt=0,
        le=9007199254740991,
    )
    fullname: str = Field(
        strict=True,
        min_length=1,
        max_length=1000,
    )


class StudentMapping(BaseModel):
    moodle_user_id: int
    moodle_name: str
    revision: str
    checked_at: datetime
    current: bool


class LocalStudent(BaseModel):
    id: int
    full_name: str
    email: str
    eligible: bool
    link: StudentMapping | None


class StudentLinksView(BaseModel):
    group_name: str
    course_name: str
    course_revision: str
    configured: bool
    items: list[LocalStudent]
