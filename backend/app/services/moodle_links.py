from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    MoodleCourseLink,
    StudyGroup,
    User,
)
from app.schemas.auth import UserResponse
from app.schemas.moodle_links import LinkSave
from app.services.moodle import (
    MoodleClient,
    MoodleError,
    read_config,
)


class MoodleLinkService:
    def __init__(self, db: Session, user: UserResponse):
        if user.role != 'admin':
            raise HTTPException(
                403,
                'Настройка интеграции доступна администратору',
            )

        self.db = db
        self.user = user

    def list(self, limit: int, offset: int):
        try:
            config = read_config()
        except MoodleError:
            config = None

        rows = self.db.execute(
            select(
                StudyGroup,
                User.full_name,
                MoodleCourseLink,
            )
            .join(
                User,
                User.id == StudyGroup.teacher_id,
            )
            .outerjoin(
                MoodleCourseLink,
                MoodleCourseLink.group_id == StudyGroup.id,
            )
            .order_by(StudyGroup.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()

        return {
            'items': [
                {
                    'id': group.id,
                    'name': group.name,
                    'owner_name': owner,
                    'link': {
                        'moodle_url': link.moodle_url,
                        'course_id': link.course_id,
                        'course_name': link.course_name,
                        'course_shortname': link.course_shortname,
                        'service_user_id': link.service_user_id,
                        'revision': link.revision,
                        'checked_at': link.checked_at,
                        'matches_configuration': bool(
                            config
                            and config.url == link.moodle_url
                        ),
                    } if link else None,
                }
                for group, owner, link in rows
            ],
            'total': self.db.scalar(
                select(func.count())
                .select_from(StudyGroup)
            ),
            'limit': limit,
            'offset': offset,
        }

    def locked_link(
        self,
        group_id: int,
        expected_revision: str | None,
    ):
        group = self.db.scalar(
            select(StudyGroup.id)
            .where(StudyGroup.id == group_id)
            .with_for_update()
        )

        if group is None:
            raise HTTPException(404, 'Группа не найдена')

        link = self.db.scalar(
            select(MoodleCourseLink)
            .where(MoodleCourseLink.group_id == group_id)
            .execution_options(populate_existing=True)
        )

        revision = link.revision if link else None

        if revision != expected_revision:
            raise HTTPException(
                409,
                'Связь уже изменена. Обновите список групп.',
            )

        return link

    @staticmethod
    def snapshot(link):
        if link is None:
            return None

        return {
            'group_id': link.group_id,
            'moodle_url': link.moodle_url,
            'course_id': link.course_id,
            'revision': link.revision,
        }

    def save(self, group_id: int, data: LinkSave):
        if self.db.get(StudyGroup, group_id) is None:
            raise HTTPException(404, 'Группа не найдена')

        try:
            config = read_config()

            if config is None:
                raise MoodleError(
                    'not_configured',
                    'Moodle не настроен.',
                    503,
                )

            if config.url != data.moodle_url:
                raise HTTPException(
                    409,
                    'Адрес Moodle изменился. '
                    'Обновите страницу и проверьте связь.',
                )

            # Не доверяем старому списку в браузере:
            # запрашиваем доступные курсы заново.
            result = MoodleClient(config).check()

        except MoodleError as exc:
            raise HTTPException(
                exc.status,
                str(exc),
            ) from None

        course = next(
            (
                course
                for course in result.courses
                if course.id == data.course_id
            ),
            None,
        )

        if course is None:
            raise HTTPException(
                422,
                'Курс больше недоступен сервисному пользователю.',
            )

        # Сетевой запрос уже завершён:
        # теперь блокируем строку группы для сохранения.
        link = self.locked_link(
            group_id,
            data.expected_revision,
        )

        old = self.snapshot(link)

        if link is None:
            link = MoodleCourseLink(group_id=group_id)
            self.db.add(link)

        link.moodle_url = config.url
        link.course_id = course.id
        link.course_name = course.fullname
        link.course_shortname = course.shortname
        link.service_user_id = result.service_user_id
        link.revision = uuid4().hex
        link.checked_at = result.checked_at
        link.updated_by = self.user.id

        self.db.add(AuditLog(
            actor_id=self.user.id,
            action='moodle.course_linked',
            source='application',
            old_value=old,
            new_value=self.snapshot(link),
        ))

        self.db.commit()

    def remove(
        self,
        group_id: int,
        expected_revision: str,
    ):
        link = self.locked_link(
            group_id,
            expected_revision,
        )

        if link is None:
            raise HTTPException(404, 'Связь не найдена')

        self.db.add(AuditLog(
            actor_id=self.user.id,
            action='moodle.course_unlinked',
            source='application',
            old_value=self.snapshot(link),
            new_value={'group_id': group_id},
        ))

        self.db.delete(link)
        self.db.commit()
