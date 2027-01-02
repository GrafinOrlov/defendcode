from datetime import datetime, timezone
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.models import (
    AuditLog, GroupMember, MoodleCourseLink, MoodleStudentLink,
    Role, StudyGroup, User,
)
from app.schemas.moodle_students import RemoteMember
from app.services.moodle import (
    FUNCTIONS, MoodleClient, MoodleError, read_config,
)
from app.services.moodle_links import MoodleLinkService


MAX_MEMBERS = 500
ROSTER_FUNCTION = 'core_enrol_get_enrolled_users'


class RosterClient(MoodleClient):
    allowed_functions = (*FUNCTIONS, ROSTER_FUNCTION)

    def members(self, course_id: int, service_user_id: int):
        info = self.check()

        if info.service_user_id != service_user_id:
            raise MoodleError(
                'identity',
                'Сервисный пользователь изменился. '
                'Перепроверьте связь курса.',
                409,
            )

        if course_id not in {
            course.id for course in info.courses
        }:
            raise MoodleError(
                'course',
                'Курс недоступен сервисному пользователю.',
                409,
            )

        options = {
            'onlyactive': '1',
            'userfields': 'id,fullname',
            'limitnumber': str(MAX_MEMBERS + 1),
            'sortby': 'id',
            'sortdirection': 'ASC',
        }

        params = {'courseid': course_id}

        for index, (name, value) in enumerate(options.items()):
            params[f'options[{index}][name]'] = name
            params[f'options[{index}][value]'] = value

        with httpx.Client(
            transport=self.transport,
            timeout=httpx.Timeout(10, connect=3),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            raw = self._call(
                client,
                ROSTER_FUNCTION,
                **params,
            )

        if not isinstance(raw, list):
            raise MoodleError(
                'format',
                'Ожидается список участников Moodle.',
            )

        if len(raw) > MAX_MEMBERS:
            raise MoodleError(
                'size',
                'Поддерживается до 500 участников курса.',
                409,
            )

        try:
            users = [
                RemoteMember.model_validate(row)
                for row in raw
            ]

        except ValidationError:
            raise MoodleError(
                'format',
                'Некорректные данные участников Moodle.',
            ) from None

        if len({user.id for user in users}) != len(users):
            raise MoodleError(
                'format',
                'В ответе Moodle повторяются ID участников.',
            )

        return [
            user for user in users
            if user.id != info.service_user_id
        ]


class StudentLinkService:
    def __init__(self, db, user):
        self.db = db
        self.user = user

        # Этот сервис уже проверяет роль администратора.
        self.courses = MoodleLinkService(db, user)

    def context(self, group_id):
        row = self.db.execute(
            select(MoodleCourseLink, StudyGroup.name)
            .join(
                StudyGroup,
                StudyGroup.id == MoodleCourseLink.group_id,
            )
            .where(MoodleCourseLink.group_id == group_id)
            .execution_options(populate_existing=True)
        ).first()

        if row is None:
            raise HTTPException(
                404,
                'Группа ещё не связана с курсом Moodle.',
            )

        return row

    def list(self, group_id):
        course, name = self.context(group_id)

        rows = self.db.execute(
            select(User, Role.name, MoodleStudentLink)
            .join(
                GroupMember,
                GroupMember.user_id == User.id,
            )
            .join(Role, Role.id == User.role_id)
            .outerjoin(
                MoodleStudentLink,
                (
                    MoodleStudentLink.group_id
                    == GroupMember.group_id
                )
                & (MoodleStudentLink.user_id == User.id),
            )
            .where(GroupMember.group_id == group_id)
            .order_by(User.id)
            .limit(MAX_MEMBERS + 1)
        ).all()

        if len(rows) > MAX_MEMBERS:
            raise HTTPException(
                409,
                'Поддерживается до 500 участников группы.',
            )

        try:
            config = read_config()
        except MoodleError:
            config = None

        configured = bool(
            config and config.url == course.moodle_url
        )

        return {
            'group_name': name,
            'course_name': course.course_name,
            'course_revision': course.revision,
            'configured': configured,
            'items': [
                {
                    'id': user.id,
                    'full_name': user.full_name,
                    'email': user.email,
                    'eligible': bool(
                        user.is_active and role == 'student'
                    ),
                    'link': {
                        'moodle_user_id': link.moodle_user_id,
                        'moodle_name': link.moodle_name,
                        'revision': link.revision,
                        'checked_at': link.checked_at,
                        'current': (
                            configured
                            and link.course_revision
                            == course.revision
                        ),
                    } if link else None,
                }
                for user, role, link in rows
            ],
        }

    def candidates(self, group_id, course_revision):
        course, _ = self.context(group_id)

        if course.revision != course_revision:
            raise HTTPException(
                409,
                'Курс изменён. Обновите страницу.',
            )

        try:
            config = read_config()

            if (
                config is None
                or config.url != course.moodle_url
            ):
                raise HTTPException(
                    409,
                    'Перепроверьте настройки '
                    'и связь курса Moodle.',
                )

            return RosterClient(config).members(
                course.course_id,
                course.service_user_id,
            )

        except MoodleError as exc:
            raise HTTPException(
                exc.status,
                str(exc),
            ) from None

    def member(self, group_id, user_id, lock=False):
        query = (
            select(User.id)
            .join(
                GroupMember,
                GroupMember.user_id == User.id,
            )
            .join(Role, Role.id == User.role_id)
            .where(
                GroupMember.group_id == group_id,
                User.id == user_id,
                User.is_active.is_(True),
                Role.name == 'student',
            )
        )

        if lock:
            query = query.with_for_update(
                of=(GroupMember, User),
            )

        if self.db.scalar(query) is None:
            raise HTTPException(
                404,
                'Активный студент этой группы не найден.',
            )

    def current(self, group_id, user_id, expected):
        link = self.db.get(
            MoodleStudentLink,
            (group_id, user_id),
            populate_existing=True,
        )

        if (link.revision if link else None) != expected:
            raise HTTPException(
                409,
                'Сопоставление изменено. Обновите страницу.',
            )

        return link

    @staticmethod
    def snapshot(link):
        return {
            'group_id': link.group_id,
            'moodle_user_id': link.moodle_user_id,
            'course_revision': link.course_revision,
        } if link else None

    def save(self, group_id, user_id, data):
        self.member(group_id, user_id)

        remote = next(
            (
                user
                for user in self.candidates(
                    group_id,
                    data.course_revision,
                )
                if user.id == data.moodle_user_id
            ),
            None,
        )

        if remote is None:
            raise HTTPException(
                422,
                'Аккаунт не найден среди '
                'доступных участников Moodle.',
            )

        # Сетевой запрос завершён. Теперь блокируем локальные
        # строки и повторно проверяем версии и членство.
        self.courses.locked_link(
            group_id,
            data.course_revision,
        )

        self.member(group_id, user_id, lock=True)

        link = self.current(
            group_id,
            user_id,
            data.expected_revision,
        )

        duplicate = self.db.scalar(
            select(MoodleStudentLink.user_id)
            .where(
                MoodleStudentLink.group_id == group_id,
                MoodleStudentLink.moodle_user_id == remote.id,
                MoodleStudentLink.user_id != user_id,
            )
        )

        if duplicate is not None:
            raise HTTPException(
                409,
                'Этот аккаунт Moodle уже связан '
                'с другим участником.',
            )

        old = self.snapshot(link)

        if link is None:
            link = MoodleStudentLink(
                group_id=group_id,
                user_id=user_id,
            )
            self.db.add(link)

        link.moodle_user_id = remote.id
        link.moodle_name = remote.fullname
        link.course_revision = data.course_revision
        link.revision = uuid4().hex
        link.checked_at = datetime.now(timezone.utc)
        link.updated_by = self.user.id

        self.db.add(AuditLog(
            actor_id=self.user.id,
            target_user_id=user_id,
            action='moodle.student_linked',
            source='application',
            old_value=old,
            new_value=self.snapshot(link),
        ))

        self.db.commit()

    def remove(self, group_id, user_id, data):
        self.courses.locked_link(
            group_id,
            data.course_revision,
        )

        link = self.current(
            group_id,
            user_id,
            data.expected_revision,
        )

        if link is None:
            raise HTTPException(
                404,
                'Сопоставление не найдено.',
            )

        self.db.add(AuditLog(
            actor_id=self.user.id,
            target_user_id=user_id,
            action='moodle.student_unlinked',
            source='application',
            old_value=self.snapshot(link),
            new_value={'group_id': group_id},
        ))

        self.db.delete(link)
        self.db.commit()
