from datetime import datetime

from pydantic import BaseModel


class ProgressBin(BaseModel):
    start: int
    end: int
    count: int


class TopicCoverage(BaseModel):
    id: int
    title: str
    theory: int
    quiz: int
    lab: int
    completed: int
    quiz_attempts: int
    quiz_failed: int
    lab_attempts: int
    lab_failed: int


class GroupAnalytics(BaseModel):
    group_id: int
    group_name: str
    generated_at: datetime
    lab_version: int
    participants: int
    total_steps: int
    average_progress: float | None
    finished: int
    histogram: list[ProgressBin]
    topics: list[TopicCoverage]
