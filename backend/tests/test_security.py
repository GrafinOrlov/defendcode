
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

if os.environ.get("POSTGRES_DB") != "defendcode_test":
    raise RuntimeError(
        "Security tests require defendcode_test database"
    )

from app.core.security import hash_password
from app.database import SessionLocal
from app.main import app
from app.models import (
    AuditLog,
    RateLimitBucket,
    Role,
    User,
)


PASSWORD = "TestPasswordForDefendCode2026"

HEADERS = {
    "X-DefendCode-Request": "1",
}


@pytest.fixture(autouse=True)
def reset_rate_limits():
    with SessionLocal() as db:
        db.execute(delete(RateLimitBucket))
        db.commit()


@pytest.fixture
def client():
    with TestClient(
        app,
        base_url="https://testserver",
        headers=HEADERS,
    ) as test_client:
        yield test_client


def register_student(client):
    data = {
        "email": f"{uuid4().hex}@example.com",
        "full_name": "Test Student",
        "password": PASSWORD,
    }

    response = client.post(
        "/api/v1/auth/register",
        json=data,
    )

    assert response.status_code == 201

    return data, response.json()


def login(client, email, password=PASSWORD):
    return client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )


def create_admin():
    email = f"{uuid4().hex}@example.com"

    with SessionLocal() as db:
        role = db.scalar(
            select(Role)
            .where(Role.name == "admin")
        )

        user = User(
            email=email,
            full_name="Test Admin",
            password_hash=hash_password(PASSWORD),
            role_id=role.id,
        )

        db.add(user)
        db.commit()

    return email


def test_registration(client):
    data, user = register_student(client)

    assert user["role"] == "student"
    assert user["is_active"] is True
    assert "password_hash" not in user
    assert "password" not in user

    response = client.post(
        "/api/v1/auth/register",
        json=data,
    )

    assert response.status_code == 409


def test_role_escalation_is_rejected(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "full_name": "Forbidden Role",
            "password": PASSWORD,
            "role": "admin",
        },
    )

    assert response.status_code == 422


def test_anonymous_access_denied(client):
    response = client.get(
        "/api/v1/admin/profile"
    )

    assert response.status_code == 401


def test_student_admin_access_denied(client):
    data, _ = register_student(client)

    response = login(client, data["email"])
    assert response.status_code == 200

    response = client.get(
        "/api/v1/admin/profile"
    )
    assert response.status_code == 403

    response = client.get(
        "/api/v1/admin/audit"
    )
    assert response.status_code == 403


def test_session_revocation(client):
    data, _ = register_student(client)

    response = login(client, data["email"])
    assert response.status_code == 200

    token = client.cookies.get(
        "defendcode_session"
    )
    assert token is not None

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200

    response = client.post(
        "/api/v1/auth/logout"
    )
    assert response.status_code == 204

    response = client.get(
        "/api/v1/auth/me",
        headers={
            "Cookie": f"defendcode_session={token}"
        },
    )

    assert response.status_code == 401


def test_csrf_header_required(client):
    data, _ = register_student(client)

    response = login(client, data["email"])
    assert response.status_code == 200

    response = client.post(
        "/api/v1/auth/logout",
        headers={
            "X-DefendCode-Request": ""
        },
    )

    assert response.status_code == 403


def test_admin_access_and_audit(client):
    admin_email = create_admin()

    _, student = register_student(client)

    response = login(client, admin_email)
    assert response.status_code == 200

    admin_id = response.json()["id"]

    response = client.get(
        "/api/v1/admin/profile"
    )

    assert response.status_code == 200
    assert response.json()["role"] == "admin"

    student_id = student["id"]

    response = client.patch(
        f"/api/v1/admin/users/{student_id}/role",
        json={"role": "teacher"},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "teacher"

    with SessionLocal() as db:
        event = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.action == "user.role_changed",
                AuditLog.target_user_id == student_id,
            )
            .order_by(AuditLog.id.desc())
            .limit(1)
        )

        assert event is not None
        assert event.actor_id == admin_id


def test_admin_cannot_block_self(client):
    email = create_admin()

    response = login(client, email)
    assert response.status_code == 200

    admin_id = response.json()["id"]

    response = client.patch(
        f"/api/v1/admin/users/{admin_id}/status",
        json={"is_active": False},
    )

    assert response.status_code == 409


def test_login_rate_limit(client):
    email = f"{uuid4().hex}@example.com"

    for _ in range(5):
        response = login(
            client,
            email,
            "InvalidPassword",
        )

        assert response.status_code == 401

    response = login(
        client,
        email,
        "InvalidPassword",
    )

    assert response.status_code == 429
    assert "Retry-After" in response.headers

    with SessionLocal() as db:
        db.execute(
            update(RateLimitBucket).values(
                expires_at=datetime.now(timezone.utc)
                - timedelta(seconds=1)
            )
        )
        db.commit()

    response = login(
        client,
        email,
        "InvalidPassword",
    )

    assert response.status_code == 401
