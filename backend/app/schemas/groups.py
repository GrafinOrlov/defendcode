from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class GroupCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')

    name: str = Field(
        strict=True,
        min_length=2,
        max_length=150,
    )

    @field_validator('name', mode='before')
    @classmethod
    def normalize_name(cls, value):
        if isinstance(value, str):
            return ' '.join(value.split())

        return value


class GroupJoin(BaseModel):
    model_config = ConfigDict(
        extra='forbid',
        str_strip_whitespace=True,
    )

    code: str = Field(
        strict=True,
        pattern=r'^[A-Za-z0-9_-]{16,64}$',
    )


class GroupView(BaseModel):
    id: int
    name: str
    teacher_name: str
    created_at: datetime
    member_count: int
    can_manage: bool
    invite_code: str | None


class GroupList(BaseModel):
    items: list[GroupView]
    total: int
    limit: int
    offset: int


class MemberView(BaseModel):
    id: int
    full_name: str
    email: str
    joined_at: datetime


class MemberList(BaseModel):
    items: list[MemberView]
    total: int
    limit: int
    offset: int


class JoinResult(BaseModel):
    group_id: int
    joined: bool


class InviteResult(BaseModel):
    invite_code: str