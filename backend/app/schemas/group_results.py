from datetime import datetime

from pydantic import BaseModel


class StudentResult(BaseModel):
    id: int
    full_name: str
    email: str
    is_active: bool
    joined_at: datetime
    completed_steps: int
    total_steps: int
    percent: int
    xp: int


class GroupResults(BaseModel):
    group_id: int
    group_name: str
    total: int
    limit: int
    offset: int
    total_steps: int
    average_percent: float
    finished_students: int
    items: list[StudentResult]


class TopicResult(BaseModel):
    slug: str
    title: str
    theory_completed: bool
    quiz_passed: bool
    quiz_attempts: int
    best_score: int | None
    lab_passed: bool
    lab_attempts: int


class StudentDetails(BaseModel):
    group_id: int
    student_id: int
    full_name: str
    lab_version: int
    topics: list[TopicResult]
