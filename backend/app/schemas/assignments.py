from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Kind = Literal['theory', 'quiz', 'lab']
Status = Literal['pending', 'overdue', 'done', 'late', 'cancelled']


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    topic_id: int = Field(strict=True, gt=0)
    kind: Kind
    due_at: AwareDatetime | None = None
    note: str = Field(default='', strict=True, max_length=1000)


class TopicChoice(BaseModel):
    id: int
    title: str


class AssignmentView(BaseModel):
    id: int
    topic_id: int
    slug: str
    title: str
    kind: Kind
    note: str
    lab_version: int | None
    supported: bool
    due_at: datetime | None
    created_at: datetime
    cancelled_at: datetime | None
    completed_at: datetime | None
    status: Status | None


class AssignmentList(BaseModel):
    group_id: int
    group_name: str
    can_manage: bool
    topics: list[TopicChoice]
    items: list[AssignmentView]
    total: int
    limit: int
    offset: int


class AssignmentMember(BaseModel):
    id: int
    full_name: str
    completed_at: datetime | None
    status: Status


class AssignmentResults(BaseModel):
    items: list[AssignmentMember]
    total: int
    limit: int
    offset: int
