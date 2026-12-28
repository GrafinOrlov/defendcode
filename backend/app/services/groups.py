from secrets import token_urlsafe

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    GroupMember,
    Role,
    StudyGroup,
    User,
)
from app.schemas.auth import UserResponse


MANAGERS = {'teacher', 'admin'}


class GroupService:
    def __init__(self, db: Session, user: UserResponse):
        self.db = db
        self.user = user

    def require_role(self, roles):
        if self.user.role not in roles:
            raise HTTPException(
                403,
                'Недостаточно прав для этой операции',
            )

    def owned(self, group_id: int, lock: bool = False):
        self.require_role(MANAGERS)

        query = select(StudyGroup).where(
            StudyGroup.id == group_id,
            StudyGroup.teacher_id == self.user.id,
        )

        if lock:
            query = query.with_for_update()

        group = self.db.scalar(query)

        if group is None:
            raise HTTPException(404, 'Группа не найдена')

        return group

    def audit(self, action: str, group_id: int):
        self.db.add(AuditLog(
            actor_id=self.user.id,
            target_user_id=self.user.id,
            action=action,
            source='application',
            new_value={'group_id': group_id},
        ))

    def save(self):
        try:
            self.db.commit()

        except IntegrityError:
            self.db.rollback()

            raise HTTPException(
                409,
                'Не удалось сохранить изменение. '
                'Обновите страницу и повторите.',
            ) from None

    def list(self, limit: int, offset: int):
        allowed = (
            StudyGroup.teacher_id == self.user.id
            if self.user.role in MANAGERS
            else select(GroupMember.group_id).where(
                GroupMember.group_id == StudyGroup.id,
                GroupMember.user_id == self.user.id,
            ).exists()
        )

        counts = (
            select(
                GroupMember.group_id,
                func.count().label('count'),
            )
            .group_by(GroupMember.group_id)
            .subquery()
        )

        total = self.db.scalar(
            select(func.count())
            .select_from(StudyGroup)
            .where(allowed)
        )

        rows = self.db.execute(
            select(
                StudyGroup,
                User.full_name,
                func.coalesce(counts.c.count, 0),
            )
            .join(
                User,
                User.id == StudyGroup.teacher_id,
            )
            .outerjoin(
                counts,
                counts.c.group_id == StudyGroup.id,
            )
            .where(allowed)
            .order_by(StudyGroup.id.desc())
            .limit(limit)
            .offset(offset)
        )

        return {
            'items': [
                {
                    'id': group.id,
                    'name': group.name,
                    'teacher_name': teacher,
                    'created_at': group.created_at,
                    'member_count': count,
                    'can_manage': self.user.role in MANAGERS,
                    'invite_code': (
                        group.invite_code
                        if self.user.role in MANAGERS
                        else None
                    ),
                }
                for group, teacher, count in rows
            ],
            'total': total,
            'limit': limit,
            'offset': offset,
        }

    def create(self, name: str):
        self.require_role(MANAGERS)

        group = StudyGroup(
            name=name,
            teacher_id=self.user.id,
            invite_code=token_urlsafe(18),
        )

        self.db.add(group)

        # Получаем ID для аудита в той же транзакции.
        try:
            self.db.flush()

        except IntegrityError:
            self.db.rollback()

            raise HTTPException(
                409,
                'Повторите создание группы',
            ) from None

        self.audit('group.created', group.id)
        self.save()

        return {
            'id': group.id,
            'name': group.name,
            'teacher_name': self.user.full_name,
            'created_at': group.created_at,
            'member_count': 0,
            'can_manage': True,
            'invite_code': group.invite_code,
        }

    def join(self, code: str):
        self.require_role({'student'})

        group = self.db.scalar(
            select(StudyGroup)
            .join(
                User,
                User.id == StudyGroup.teacher_id,
            )
            .join(
                Role,
                Role.id == User.role_id,
            )
            .where(
                StudyGroup.invite_code == code,
                User.is_active.is_(True),
                Role.name.in_(MANAGERS),
            )
            .with_for_update(of=StudyGroup)
        )

        if group is None:
            raise HTTPException(
                404,
                'Код неверен или группа недоступна',
            )

        added = self.db.scalar(
            insert(GroupMember)
            .values(
                group_id=group.id,
                user_id=self.user.id,
            )
            .on_conflict_do_nothing(
                index_elements=['group_id', 'user_id'],
            )
            .returning(GroupMember.user_id)
        )

        if added is not None:
            self.audit('group.joined', group.id)

        self.save()

        return {
            'group_id': group.id,
            'joined': added is not None,
        }

    def members(
        self,
        group_id: int,
        limit: int,
        offset: int,
    ):
        self.owned(group_id)

        total = self.db.scalar(
            select(func.count())
            .select_from(GroupMember)
            .where(GroupMember.group_id == group_id)
        )

        rows = self.db.execute(
            select(
                User.id,
                User.full_name,
                User.email,
                GroupMember.joined_at,
            )
            .join(
                GroupMember,
                GroupMember.user_id == User.id,
            )
            .where(GroupMember.group_id == group_id)
            .order_by(
                GroupMember.joined_at,
                User.id,
            )
            .limit(limit)
            .offset(offset)
        )

        return {
            'items': [
                dict(row)
                for row in rows.mappings()
            ],
            'total': total,
            'limit': limit,
            'offset': offset,
        }

    def rotate(self, group_id: int):
        group = self.owned(group_id, lock=True)
        group.invite_code = token_urlsafe(18)

        self.audit('group.invite_rotated', group.id)
        self.save()

        return {
            'invite_code': group.invite_code,
        }

    def leave(self, group_id: int):
        self.require_role({'student'})

        removed = self.db.scalar(
            delete(GroupMember)
            .where(
                GroupMember.group_id == group_id,
                GroupMember.user_id == self.user.id,
            )
            .returning(GroupMember.user_id)
        )

        if removed is not None:
            self.audit('group.left', group_id)

        self.save()