from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TopicCard(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    summary: str
    cwe_id: int
    passing_score: int

    theory_completed: bool = False
    attempts_count: int = 0
    best_score: int | None = None
    quiz_passed: bool = False


class TopicDetail(TopicCard):
    theory: str


class QuestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    prompt: str
    options: list[str]


class QuizResponse(BaseModel):
    topic_id: int
    passing_score: int
    questions: list[QuestionResponse]


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: int = Field(
        strict=True,
        gt=0,
    )

    selected_option: int = Field(
        strict=True,
        ge=0,
        le=9,
    )


class QuizSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[AnswerRequest] = Field(
        min_length=1,
        max_length=50,
    )

    @model_validator(mode="after")
    def reject_duplicate_questions(self):
        ids = [
            answer.question_id
            for answer in self.answers
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "На каждый вопрос нужен ровно один ответ"
            )

        return self


class AnswerFeedback(BaseModel):
    question_id: int
    prompt: str
    options: list[str]
    selected_option: int
    correct_option: int
    is_correct: bool
    explanation: str


class AttemptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    topic_id: int
    score: int
    correct_answers: int
    total_questions: int
    passed: bool
    created_at: datetime
    feedback: list[AnswerFeedback]


class TheoryCompletionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    topic_id: int
    completed_at: datetime