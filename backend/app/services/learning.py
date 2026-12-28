from app.services.progress import sync_rewards
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    LearningTopic,
    QuizAttempt,
    QuizQuestion,
    TheoryCompletion,
)
from app.schemas.learning import (
    AnswerFeedback,
    QuizSubmission,
    TopicCard,
    TopicDetail,
)


class LearningError(Exception):
    def __init__(
        self,
        detail: str,
        status_code: int = 422,
    ):
        super().__init__(detail)

        self.detail = detail
        self.status_code = status_code


def grade_answers(
    questions: list[QuizQuestion],
    submission: QuizSubmission,
) -> list[AnswerFeedback]:
    if not questions:
        raise LearningError(
            "Тест пока не подготовлен",
            409,
        )

    answers = {
        answer.question_id: answer.selected_option
        for answer in submission.answers
    }

    expected_ids = {
        question.id
        for question in questions
    }

    if set(answers) != expected_ids:
        raise LearningError(
            "Нужно ответить на все вопросы именно этого теста"
        )

    feedback = []

    for question in questions:
        selected = answers[question.id]

        if not 0 <= selected < len(question.options):
            raise LearningError(
                "Выбран несуществующий вариант ответа"
            )

        feedback.append(
            AnswerFeedback(
                question_id=question.id,
                prompt=question.prompt,
                options=question.options,
                selected_option=selected,
                correct_option=question.correct_option,
                is_correct=(
                    selected == question.correct_option
                ),
                explanation=question.explanation,
            )
        )

    return feedback


class LearningService:
    def __init__(self, db: Session):
        self.db = db

    def get_topic(self, slug: str) -> LearningTopic:
        topic = self.db.scalar(
            select(LearningTopic)
            .where(LearningTopic.slug == slug)
        )

        if topic is None:
            raise LearningError(
                "Учебная тема не найдена",
                404,
            )

        return topic

    def list_topics(
        self,
        user_id: int,
    ) -> list[TopicCard]:
        statistics = (
            select(
                QuizAttempt.topic_id,
                func.count().label("attempts_count"),
                func.max(
                    QuizAttempt.score
                ).label("best_score"),
                func.sum(
                    case(
                        (QuizAttempt.passed, 1),
                        else_=0,
                    )
                ).label("passed_count"),
            )
            .where(QuizAttempt.user_id == user_id)
            .group_by(QuizAttempt.topic_id)
            .subquery()
        )

        rows = self.db.execute(
            select(
                LearningTopic,
                statistics.c.attempts_count,
                statistics.c.best_score,
                statistics.c.passed_count,
                TheoryCompletion.completed_at,
            )
            .outerjoin(
                statistics,
                statistics.c.topic_id == LearningTopic.id,
            )
            .outerjoin(
                TheoryCompletion,
                (
                    TheoryCompletion.topic_id
                    == LearningTopic.id
                )
                & (
                    TheoryCompletion.user_id
                    == user_id
                ),
            )
            .order_by(
                LearningTopic.position,
                LearningTopic.id,
            )
        )

        return [
            TopicCard.model_validate(topic).model_copy(
                update={
                    "attempts_count": count or 0,
                    "best_score": best,
                    "quiz_passed": bool(passed),
                    "theory_completed": (
                        completed_at is not None
                    ),
                }
            )
            for topic, count, best, passed, completed_at in rows
        ]

    def topic_detail(
        self,
        slug: str,
        user_id: int,
    ) -> TopicDetail:
        topic = self.get_topic(slug)

        card = next(
            card
            for card in self.list_topics(user_id)
            if card.id == topic.id
        )

        return TopicDetail(
            **card.model_dump(),
            theory=topic.theory,
        )

    def questions(
        self,
        topic_id: int,
    ) -> list[QuizQuestion]:
        return list(
            self.db.scalars(
                select(QuizQuestion)
                .where(
                    QuizQuestion.topic_id == topic_id
                )
                .order_by(
                    QuizQuestion.position,
                    QuizQuestion.id,
                )
            )
        )

    def submit(
        self,
        slug: str,
        user_id: int,
        data: QuizSubmission,
    ) -> QuizAttempt:
        topic = self.get_topic(slug)

        feedback = grade_answers(
            self.questions(topic.id),
            data,
        )

        correct = sum(
            answer.is_correct
            for answer in feedback
        )

        score = correct * 100 // len(feedback)

        attempt = QuizAttempt(
            user_id=user_id,
            topic_id=topic.id,
            score=score,
            correct_answers=correct,
            total_questions=len(feedback),
            passed=score >= topic.passing_score,
            feedback=[
                answer.model_dump()
                for answer in feedback
            ],
        )

        self.db.add(attempt)
        sync_rewards(self.db, user_id)
        self.db.commit()
        self.db.refresh(attempt)

        return attempt

    def attempts(
        self,
        slug: str,
        user_id: int,
        limit: int,
        offset: int,
    ):
        topic = self.get_topic(slug)

        return list(
            self.db.scalars(
                select(QuizAttempt)
                .where(
                    QuizAttempt.topic_id == topic.id,
                    QuizAttempt.user_id == user_id,
                )
                .order_by(QuizAttempt.id.desc())
                .limit(limit)
                .offset(offset)
            )
        )

    def complete_theory(
        self,
        slug: str,
        user_id: int,
    ) -> TheoryCompletion:
        topic = self.get_topic(slug)

        self.db.execute(
            insert(TheoryCompletion)
            .values(
                user_id=user_id,
                topic_id=topic.id,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    "user_id",
                    "topic_id",
                ]
            )
        )

        sync_rewards(self.db, user_id)
        self.db.commit()

        return self.db.get(
            TheoryCompletion,
            (user_id, topic.id),
        )