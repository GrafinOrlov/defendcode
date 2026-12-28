from fastapi import HTTPException
from sqlalchemy import case, func, select, union_all
from sqlalchemy.orm import Session

from app.models import (
    GroupMember, LabAttempt, LearningTopic,
    QuizAttempt, TheoryCompletion, User, XpEvent,
)
from app.schemas.auth import UserResponse
from app.services.groups import GroupService
from app.services.lab_content import LABS, LAB_VERSION


class GroupResultsService:
    def __init__(self, db: Session, user: UserResponse):
        self.db = db
        self.access = GroupService(db, user)

    def overview(self, group_id: int, limit: int, offset: int):
        group = self.access.owned(group_id)
        total_steps = len(LABS) * 3

        members = select(GroupMember.user_id).where(
            GroupMember.group_id == group_id,
        )
        course = select(LearningTopic.id).where(
            LearningTopic.slug.in_(list(LABS)),
        )

        completed = union_all(
            select(TheoryCompletion.user_id, TheoryCompletion.topic_id)
            .where(
                TheoryCompletion.user_id.in_(members),
                TheoryCompletion.topic_id.in_(course),
            ),
            select(QuizAttempt.user_id, QuizAttempt.topic_id)
            .where(
                QuizAttempt.user_id.in_(members),
                QuizAttempt.topic_id.in_(course),
                QuizAttempt.passed.is_(True),
            ).distinct(),
            select(LabAttempt.user_id, LabAttempt.topic_id)
            .where(
                LabAttempt.user_id.in_(members),
                LabAttempt.topic_id.in_(course),
                LabAttempt.task_version == LAB_VERSION,
                LabAttempt.passed.is_(True),
            ).distinct(),
        ).subquery()

        steps = select(
            completed.c.user_id,
            func.count().label('done'),
        ).group_by(completed.c.user_id).subquery()

        rewards = select(
            XpEvent.user_id,
            func.sum(XpEvent.points).label('xp'),
        ).where(
            XpEvent.user_id.in_(members),
        ).group_by(XpEvent.user_id).subquery()

        roster = (
            select(
                User.id, User.full_name, User.email,
                User.is_active, GroupMember.joined_at,
                func.coalesce(steps.c.done, 0).label('completed_steps'),
                func.coalesce(rewards.c.xp, 0).label('xp'),
            )
            .join(GroupMember, GroupMember.user_id == User.id)
            .outerjoin(steps, steps.c.user_id == User.id)
            .outerjoin(rewards, rewards.c.user_id == User.id)
            .where(GroupMember.group_id == group_id)
            .subquery()
        )

        total, mean, finished = self.db.execute(select(
            func.count(roster.c.id),
            func.avg(roster.c.completed_steps),
            func.sum(case(
                (roster.c.completed_steps == total_steps, 1),
                else_=0,
            )),
        )).one()

        rows = self.db.execute(
            select(roster)
            .order_by(roster.c.joined_at, roster.c.id)
            .limit(limit).offset(offset)
        ).mappings()

        return {
            'group_id': group.id,
            'group_name': group.name,
            'total': total,
            'limit': limit,
            'offset': offset,
            'total_steps': total_steps,
            'average_percent': round(float(mean or 0) * 100 / total_steps, 1),
            'finished_students': finished or 0,
            'items': [dict(
                row,
                total_steps=total_steps,
                percent=row['completed_steps'] * 100 // total_steps,
            ) for row in rows],
        }

    def student(self, group_id: int, student_id: int):
        self.access.owned(group_id)

        name = self.db.scalar(
            select(User.full_name)
            .join(GroupMember, GroupMember.user_id == User.id)
            .where(
                GroupMember.group_id == group_id,
                GroupMember.user_id == student_id,
            )
        )
        if name is None:
            raise HTTPException(404, 'Участник группы не найден')

        topics = self.db.scalars(
            select(LearningTopic)
            .where(LearningTopic.slug.in_(list(LABS)))
            .order_by(LearningTopic.position, LearningTopic.id)
        ).all()
        topic_ids = [topic.id for topic in topics]

        theory = set(self.db.scalars(
            select(TheoryCompletion.topic_id).where(
                TheoryCompletion.user_id == student_id,
                TheoryCompletion.topic_id.in_(topic_ids),
            )
        ))

        def attempts(model, *conditions):
            columns = [
                model.topic_id,
                func.count().label('attempts'),
                func.max(case((model.passed.is_(True), 1), else_=0)).label('passed'),
            ]
            if model is QuizAttempt:
                columns.append(func.max(model.score).label('best_score'))

            rows = self.db.execute(
                select(*columns).where(
                    model.user_id == student_id,
                    model.topic_id.in_(topic_ids),
                    *conditions,
                ).group_by(model.topic_id)
            ).mappings()

            return {row['topic_id']: row for row in rows}

        quizzes = attempts(QuizAttempt)
        labs = attempts(LabAttempt, LabAttempt.task_version == LAB_VERSION)

        return {
            'group_id': group_id,
            'student_id': student_id,
            'full_name': name,
            'lab_version': LAB_VERSION,
            'topics': [
                {
                    'slug': topic.slug,
                    'title': topic.title,
                    'theory_completed': topic.id in theory,
                    'quiz_passed': bool(quizzes.get(topic.id, {}).get('passed')),
                    'quiz_attempts': quizzes.get(topic.id, {}).get('attempts', 0),
                    'best_score': quizzes.get(topic.id, {}).get('best_score'),
                    'lab_passed': bool(labs.get(topic.id, {}).get('passed')),
                    'lab_attempts': labs.get(topic.id, {}).get('attempts', 0),
                }
                for topic in topics
            ],
        }
