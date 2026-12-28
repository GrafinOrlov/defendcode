from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


Revision = Annotated[
    str,
    Field(strict=True, pattern=r'^[0-9a-f]{32}$'),
]


class LinkSave(BaseModel):
    model_config = ConfigDict(extra='forbid')

    course_id: int = Field(
        strict=True,
        gt=0,
        le=9223372036854775807,
    )

    moodle_url: str = Field(
        strict=True,
        min_length=1,
        max_length=2048,
    )

    expected_revision: Revision | None


class LinkDelete(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: Revision


class LinkView(BaseModel):
    moodle_url: str
    course_id: int
    course_name: str
    course_shortname: str
    service_user_id: int
    revision: str
    checked_at: datetime
    matches_configuration: bool


class GroupLinkView(BaseModel):
    id: int
    name: str
    owner_name: str
    link: LinkView | None


class LinksPage(BaseModel):
    items: list[GroupLinkView]
    total: int
    limit: int
    offset: int
