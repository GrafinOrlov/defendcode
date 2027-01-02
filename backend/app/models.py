
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    func,
    true,
    Integer,
    Float
)
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base
from sqlalchemy import BigInteger
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import CheckConstraint, Index, Text, UniqueConstraint

class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)

    name: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        nullable=False,
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)

    email: Mapped[str] = mapped_column(
        String(254),
        unique=True,
        nullable=False,
    )

    full_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class StudyGroup(Base):
    __tablename__ = "study_groups"

    id: Mapped[int] = mapped_column(primary_key=True)

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    invite_code: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class GroupMember(Base):
    __tablename__ = "group_members"

    group_id: Mapped[int] = mapped_column(
        ForeignKey("study_groups.id", ondelete="CASCADE"),
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    actor_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        index=True,
    )

    target_user_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        index=True,
    )

    action: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )

    source: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    old_value: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    new_value: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"

    bucket_key: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )

    request_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

class LearningTopic(Base):
    __tablename__ = "learning_topics"
    __table_args__ = (
        CheckConstraint(
            "passing_score BETWEEN 1 AND 100",
            name="ck_topic_score",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    slug: Mapped[str] = mapped_column(
        String(80),
        unique=True,
    )

    title: Mapped[str] = mapped_column(String(160))
    summary: Mapped[str] = mapped_column(String(500))
    theory: Mapped[str] = mapped_column(Text)
    cwe_id: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)

    passing_score: Mapped[int] = mapped_column(
        Integer,
        server_default="60",
    )


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"
    __table_args__ = (
        UniqueConstraint(
            "topic_id",
            "position",
            name="uq_question_position",
        ),
        CheckConstraint(
            "jsonb_typeof(options) = 'array' "
            "AND jsonb_array_length(options) BETWEEN 2 AND 10 "
            "AND correct_option >= 0 "
            "AND correct_option < jsonb_array_length(options)",
            name="ck_question_options",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    topic_id: Mapped[int] = mapped_column(
        ForeignKey(
            "learning_topics.id",
            ondelete="CASCADE",
        ),
    )

    position: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(JSONB)
    correct_option: Mapped[int] = mapped_column(Integer)
    explanation: Mapped[str] = mapped_column(Text)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        CheckConstraint(
            "score BETWEEN 0 AND 100",
            name="ck_attempt_score",
        ),
        CheckConstraint(
            "total_questions > 0 AND correct_answers >= 0 "
            "AND correct_answers <= total_questions",
            name="ck_attempt_counts",
        ),
        Index(
            "ix_attempt_user_topic_id",
            "user_id",
            "topic_id",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
    )

    topic_id: Mapped[int] = mapped_column(
        ForeignKey(
            "learning_topics.id",
            ondelete="RESTRICT",
        ),
        index=True,
    )

    score: Mapped[int] = mapped_column(Integer)
    correct_answers: Mapped[int] = mapped_column(Integer)
    total_questions: Mapped[int] = mapped_column(Integer)
    passed: Mapped[bool] = mapped_column(Boolean)
    feedback: Mapped[list[dict]] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class TheoryCompletion(Base):
    __tablename__ = "theory_completions"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    topic_id: Mapped[int] = mapped_column(
        ForeignKey("learning_topics.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class DataSource(Base):
    __tablename__ = "data_sources"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    publisher: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(Text)
    license_url: Mapped[str] = mapped_column(Text)


class ImportRun(Base):
    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    source_code: Mapped[str] = mapped_column(
        ForeignKey("data_sources.code", ondelete="RESTRICT"),
        index=True,
    )

    version: Mapped[str] = mapped_column(String(32))
    source_date: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    counts: Mapped[dict] = mapped_column(JSONB)

    loaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class CweWeakness(Base):
    __tablename__ = "cwe_weaknesses"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=False,
    )

    name: Mapped[str] = mapped_column(Text)
    abstraction: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(50))


class CweRelation(Base):
    __tablename__ = "cwe_relations"

    source_id: Mapped[int] = mapped_column(
        ForeignKey("cwe_weaknesses.id", ondelete="CASCADE"),
        primary_key=True,
    )

    target_id: Mapped[int] = mapped_column(
        ForeignKey("cwe_weaknesses.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    nature: Mapped[str] = mapped_column(String(50), primary_key=True)
    view_id: Mapped[int] = mapped_column(Integer, primary_key=True)


class CveRecord(Base):
    __tablename__ = "cve_records"

    __table_args__ = (
        CheckConstraint(
            "cvss31 BETWEEN 0 AND 10",
            name="ck_cve_cvss31",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    feed_year: Mapped[int] = mapped_column(Integer, index=True)

    published: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    modified: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    status: Mapped[str] = mapped_column(String(50))
    cvss31: Mapped[float | None] = mapped_column(Float)
    cvss31_source: Mapped[str | None] = mapped_column(Text)


class CveWeakness(Base):
    __tablename__ = "cve_weaknesses"

    cve_id: Mapped[str] = mapped_column(
        ForeignKey("cve_records.id", ondelete="CASCADE"),
        primary_key=True,
    )

    cwe_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )


class LabAttempt(Base):
    __tablename__ = "lab_attempts"

    __table_args__ = (
        Index(
            "ix_lab_attempt_user_topic_version_id",
            "user_id",
            "topic_id",
            "task_version",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
    )

    topic_id: Mapped[int] = mapped_column(
        ForeignKey("learning_topics.id", ondelete="RESTRICT"),
        index=True,
    )

    task_version: Mapped[int] = mapped_column(Integer)

    source: Mapped[str] = mapped_column(Text)
    passed: Mapped[bool] = mapped_column(Boolean)
    feedback: Mapped[list[dict]] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class XpEvent(Base):
    __tablename__ = 'xp_events'

    __table_args__ = (
        CheckConstraint(
            'points > 0',
            name='ck_xp_positive',
        ),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey('users.id', ondelete='CASCADE'),
        primary_key=True,
    )

    event_key: Mapped[str] = mapped_column(
        String(80),
        primary_key=True,
    )

    points: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(220))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class GroupAssignment(Base):
    __tablename__ = 'group_assignments'

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey('study_groups.id', ondelete='CASCADE'),
    )
    topic_id: Mapped[int] = mapped_column(
        ForeignKey('learning_topics.id', ondelete='RESTRICT'),
        index=True,
    )
    creator_id: Mapped[int] = mapped_column(
        ForeignKey('users.id', ondelete='RESTRICT'),
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(16))
    lab_version: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(1000), default='')
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "kind IN ('theory', 'quiz', 'lab')",
            name='ck_assignment_kind',
        ),
        CheckConstraint(
            "(kind = 'lab' AND lab_version IS NOT NULL AND lab_version > 0) "
            "OR (kind <> 'lab' AND lab_version IS NULL)",
            name='ck_assignment_version',
        ),
        Index(
            'uq_assignment_active',
            'group_id', 'topic_id', 'kind',
            unique=True,
            postgresql_where=cancelled_at.is_(None),
        ),
        Index('ix_assignment_group_id', 'group_id', 'id'),
    )


class MoodleCourseLink(Base):
    __tablename__ = 'moodle_course_links'

    group_id: Mapped[int] = mapped_column(
        ForeignKey('study_groups.id', ondelete='CASCADE'),
        primary_key=True,
    )

    moodle_url: Mapped[str] = mapped_column(String(2048))
    course_id: Mapped[int] = mapped_column(BigInteger)
    course_name: Mapped[str] = mapped_column(String(1000))
    course_shortname: Mapped[str] = mapped_column(String(500))
    service_user_id: Mapped[int] = mapped_column(BigInteger)
    revision: Mapped[str] = mapped_column(String(32))
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    updated_by: Mapped[int] = mapped_column(
        ForeignKey('users.id', ondelete='RESTRICT'),
    )




from sqlalchemy import ForeignKeyConstraint


class MoodleStudentLink(Base):
    __tablename__ = 'moodle_student_links'

    group_id: Mapped[int] = mapped_column(
        ForeignKey('moodle_course_links.group_id', ondelete='CASCADE'),
        primary_key=True,
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    moodle_user_id: Mapped[int] = mapped_column(BigInteger)
    moodle_name: Mapped[str] = mapped_column(String(1000))
    course_revision: Mapped[str] = mapped_column(String(32))
    revision: Mapped[str] = mapped_column(String(32))

    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    updated_by: Mapped[int] = mapped_column(
        ForeignKey('users.id', ondelete='RESTRICT'),
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ['group_id', 'user_id'],
            ['group_members.group_id', 'group_members.user_id'],
            ondelete='CASCADE',
            name='fk_moodle_student_membership',
        ),
        UniqueConstraint(
            'group_id',
            'moodle_user_id',
            name='uq_moodle_student_remote',
        ),
    )
