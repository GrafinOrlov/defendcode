# assignment-archive-v1
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog, GroupAssignment, GroupMember, LabAttempt, LearningTopic,
    QuizAttempt, StudyGroup, TheoryCompletion, User,
)
from app.schemas.assignments import AssignmentCreate
from app.schemas.auth import UserResponse
from app.services.groups import GroupService, MANAGERS
from app.services.lab_content import LABS, LAB_VERSION


def utc(value):
    if value is None:
        return None

    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def assignment_status(completed_at, due_at, cancelled_at, now):
    if cancelled_at is not None:
        return 'cancelled'

    completed_at, due_at = utc(completed_at), utc(due_at)

    if completed_at is not None:
        return (
            'late'
            if due_at is not None and completed_at > due_at
            else 'done'
        )

    return (
        'overdue'
        if due_at is not None and utc(now) > due_at
        else 'pending'
    )


def completion_map(db: Session, users: list[int], topics: list[int]):
    result = {}

    if not users or not topics:
        return result

    for model, kind, timestamp in (
        (TheoryCompletion, 'theory', TheoryCompletion.completed_at),
        (QuizAttempt, 'quiz', QuizAttempt.created_at),
        (LabAttempt, 'lab', LabAttempt.created_at),
    ):
        keys = [model.user_id, model.topic_id]

        conditions = [
            model.user_id.in_(users),
            model.topic_id.in_(topics),
        ]

        if kind != 'theory':
            conditions.append(model.passed.is_(True))

        if kind == 'lab':
            keys.append(model.task_version)

        rows = db.execute(
            select(*keys, func.min(timestamp))
            .where(*conditions)
            .group_by(*keys)
        )

        for row in rows:
            version = row[2] if kind == 'lab' else None

            result[
                (row[0], row[1], kind, version)
            ] = utc(row[-1])

    return result


class AssignmentService:
    def __init__(self, db: Session, user: UserResponse):
        self.db = db
        self.user = user
        self.groups = GroupService(db, user)

    def access(self, group_id):
        if self.user.role in MANAGERS:
            return self.groups.owned(group_id)

        group = self.db.scalar(
            select(StudyGroup)
            .join(
                GroupMember,
                GroupMember.group_id == StudyGroup.id,
            )
            .where(
                StudyGroup.id == group_id,
                GroupMember.user_id == self.user.id,
            )
        )

        if group is None:
            raise HTTPException(404, 'Группа не найдена')

        return group

    def list(self, group_id, limit, offset, view='active'):
        group = self.access(group_id)
        manager = self.user.role in MANAGERS

        if view not in ('active', 'cancelled'):
            raise HTTPException(
                422,
                'Недопустимый раздел назначений',
            )

        if view == 'cancelled' and not manager:
            raise HTTPException(
                403,
                'История отмен доступна только владельцу группы',
            )

        conditions = (
            GroupAssignment.group_id == group_id,
            GroupAssignment.cancelled_at.is_(None)
            if view == 'active'
            else GroupAssignment.cancelled_at.is_not(None),
        )

        total = self.db.scalar(
            select(func.count())
            .select_from(GroupAssignment)
            .where(*conditions)
        )

        rows = self.db.execute(
            select(GroupAssignment, LearningTopic)
            .join(
                LearningTopic,
                LearningTopic.id == GroupAssignment.topic_id,
            )
            .where(*conditions)
            .order_by(GroupAssignment.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()

        completed = completion_map(
            self.db,
            [] if manager else [self.user.id],
            list({task.topic_id for task, _ in rows}),
        )

        now = datetime.now(timezone.utc)
        items = []

        for task, topic in rows:
            moment = completed.get((
                self.user.id,
                task.topic_id,
                task.kind,
                task.lab_version,
            ))

            items.append({
                'id': task.id,
                'topic_id': topic.id,
                'slug': topic.slug,
                'title': topic.title,
                'kind': task.kind,
                'note': task.note,
                'lab_version': task.lab_version,
                'supported': (
                    task.kind != 'lab'
                    or task.lab_version == LAB_VERSION
                ),
                'created_at': utc(task.created_at),
                'due_at': utc(task.due_at),
                'cancelled_at': utc(task.cancelled_at),
                'completed_at': moment,
                'status': (
                    None
                    if manager
                    else assignment_status(
                        moment,
                        task.due_at,
                        task.cancelled_at,
                        now,
                    )
                ),
            })

        choices = (
            self.db.execute(
                select(LearningTopic.id, LearningTopic.title)
                .where(LearningTopic.slug.in_(list(LABS)))
                .order_by(
                    LearningTopic.position,
                    LearningTopic.id,
                )
            ).mappings().all()
            if manager else []
        )

        return {
            'group_id': group.id,
            'group_name': group.name,
            'can_manage': manager,
            'topics': choices,
            'items': items,
            'total': total,
            'limit': limit,
            'offset': offset,
        }

    def create(self, group_id, data: AssignmentCreate):
        self.groups.owned(group_id, lock=True)

        topic = self.db.get(LearningTopic, data.topic_id)

        if topic is None or topic.slug not in LABS:
            raise HTTPException(
                404,
                'Учебная тема не найдена',
            )

        if (
            data.due_at is not None
            and data.due_at <= datetime.now(timezone.utc)
        ):
            raise HTTPException(
                422,
                'Срок должен находиться в будущем',
            )

        task = GroupAssignment(
            group_id=group_id,
            topic_id=topic.id,
            creator_id=self.user.id,
            kind=data.kind,
            note=data.note,
            due_at=utc(data.due_at),
            lab_version=(
                LAB_VERSION if data.kind == 'lab' else None
            ),
        )

        try:
            self.db.add(task)
            self.db.flush()

            self.db.add(AuditLog(
                actor_id=self.user.id,
                action='assignment.created',
                source='application',
                new_value={
                    'group_id': group_id,
                    'assignment_id': task.id,
                    'topic_id': topic.id,
                    'kind': task.kind,
                    'due_at': (
                        task.due_at.isoformat()
                        if task.due_at else None
                    ),
                    'lab_version': task.lab_version,
                },
            ))

            self.db.commit()

        except IntegrityError as exc:
            self.db.rollback()

            constraint = getattr(
                getattr(exc.orig, 'diag', None),
                'constraint_name',
                None,
            )

            if constraint == 'uq_assignment_active':
                raise HTTPException(
                    409,
                    'Такое активное назначение уже есть. '
                    'Сначала отмените его.',
                ) from None

            raise

    def get(self, group_id, assignment_id):
        task = self.db.scalar(
            select(GroupAssignment)
            .where(
                GroupAssignment.id == assignment_id,
                GroupAssignment.group_id == group_id,
            )
        )

        if task is None:
            raise HTTPException(
                404,
                'Назначение не найдено',
            )

        return task

    def cancel(self, group_id, assignment_id):
        self.groups.owned(group_id, lock=True)
        task = self.get(group_id, assignment_id)

        if task.cancelled_at is None:
            task.cancelled_at = datetime.now(timezone.utc)

            self.db.add(AuditLog(
                actor_id=self.user.id,
                action='assignment.cancelled',
                source='application',
                new_value={
                    'group_id': group_id,
                    'assignment_id': task.id,
                },
            ))

        self.db.commit()

    def results(self, group_id, assignment_id, limit, offset):
        self.groups.owned(group_id)
        task = self.get(group_id, assignment_id)

        query = (
            select(User.id, User.full_name)
            .join(
                GroupMember,
                GroupMember.user_id == User.id,
            )
            .where(GroupMember.group_id == group_id)
        )

        rows = self.db.execute(
            query.order_by(User.id)
            .limit(limit)
            .offset(offset)
        ).all()

        total = self.db.scalar(
            select(func.count())
            .select_from(GroupMember)
            .where(GroupMember.group_id == group_id)
        )

        completed = completion_map(
            self.db,
            [row.id for row in rows],
            [task.topic_id],
        )

        now = datetime.now(timezone.utc)
        items = []

        for row in rows:
            moment = completed.get((
                row.id,
                task.topic_id,
                task.kind,
                task.lab_version,
            ))

            items.append({
                'id': row.id,
                'full_name': row.full_name,
                'completed_at': moment,
                'status': assignment_status(
                    moment,
                    task.due_at,
                    task.cancelled_at,
                    now,
                ),
            })

        return {
            'items': items,
            'total': total,
            'limit': limit,
            'offset': offset,
        }
