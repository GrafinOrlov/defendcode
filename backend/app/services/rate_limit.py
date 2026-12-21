
import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import RateLimitBucket


LOGIN_EMAIL_LIMIT = 5
LOGIN_IP_LIMIT = 30
REGISTER_IP_LIMIT = 10
WINDOW_SECONDS = 60


class RateLimitExceededError(Exception):
    pass


class RateLimitService:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def make_key(scope: str, identifier: str) -> str:
        value = f"{scope}:{identifier}"

        return hashlib.sha256(
            value.encode("utf-8")
        ).hexdigest()

    def consume(
        self,
        scope: str,
        identifier: str,
        limit: int,
    ) -> bool:
        key = self.make_key(scope, identifier)

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(
            seconds=WINDOW_SECONDS
        )

        expired = RateLimitBucket.expires_at <= now

        statement = insert(RateLimitBucket).values(
            bucket_key=key,
            request_count=1,
            expires_at=expires_at,
        )

        statement = statement.on_conflict_do_update(
            index_elements=[
                RateLimitBucket.bucket_key
            ],
            set_={
                "request_count": case(
                    (expired, 1),
                    else_=RateLimitBucket.request_count + 1,
                ),
                "expires_at": case(
                    (expired, expires_at),
                    else_=RateLimitBucket.expires_at,
                ),
            },
            where=or_(
                expired,
                RateLimitBucket.request_count < limit,
            ),
        ).returning(RateLimitBucket.bucket_key)

        result = self.db.execute(
            statement
        ).scalar_one_or_none()

        return result is not None

    def check_login(
        self,
        email: str,
        ip_address: str,
    ) -> None:
        ip_allowed = self.consume(
            "login_ip",
            ip_address,
            LOGIN_IP_LIMIT,
        )

        if not ip_allowed:
            self.db.commit()
            raise RateLimitExceededError()

        email_allowed = self.consume(
            "login_email",
            email.lower(),
            LOGIN_EMAIL_LIMIT,
        )

        self.db.commit()

        if not email_allowed:
            raise RateLimitExceededError()

    def check_registration(
        self,
        ip_address: str,
    ) -> None:
        allowed = self.consume(
            "register_ip",
            ip_address,
            REGISTER_IP_LIMIT,
        )

        self.db.commit()

        if not allowed:
            raise RateLimitExceededError()
