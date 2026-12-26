import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

if os.environ.get("POSTGRES_DB") != "defendcode_test":
    raise RuntimeError(
        "Learning tests require defendcode_test database"
    )

from app.database import SessionLocal
from app.main import app
from app.models import (
    LearningTopic,
    QuizQuestion,
    RateLimitBucket,
)
from app.seed_learning import seed_learning


BASE = "/api/v1/learning/topics"
TOPIC = f"{BASE}/sql-injection"

HEADERS = {
    "X-DefendCode-Request": "1",
}

PASSWORD = "LearningTestPassword2026"


def sign_in(client):
    email = f"{uuid4().hex}@example.com"

    data = {
        "email": email,
        "password": PASSWORD,
        "full_name": "Learning Student",
    }

    response = client.post(
        "/api/v1/auth/register",
        json=data,
    )
    assert response.status_code == 201

    del data["full_name"]

    response = client.post(
        "/api/v1/auth/login",
        json=data,
    )
    assert response.status_code == 200


@pytest.fixture
def client():
    with SessionLocal.begin() as db:
        db.execute(delete(RateLimitBucket))
        seed_learning(db)

    with TestClient(
        app,
        base_url="https://testserver",
        headers=HEADERS,
    ) as current:
        sign_in(current)
        yield current


def correct_payload():
    with SessionLocal() as db:
        topic_id = db.scalar(
            select(LearningTopic.id)
            .where(
                LearningTopic.slug == "sql-injection"
            )
        )

        questions = db.scalars(
            select(QuizQuestion)
            .where(
                QuizQuestion.topic_id == topic_id
            )
            .order_by(QuizQuestion.position)
        )

        return {
            "answers": [
                {
                    "question_id": question.id,
                    "selected_option": question.correct_option,
                }
                for question in questions
            ]
        }


def test_learning_flow(client):
    quiz = client.get(f"{TOPIC}/quiz")

    assert quiz.status_code == 200

    for question in quiz.json()["questions"]:
        assert set(question) == {
            "id",
            "prompt",
            "options",
        }

    assert client.get(TOPIC).json()["theory"]

    response = client.post(
        f"{TOPIC}/attempts",
        json=correct_payload(),
    )

    assert response.status_code == 201
    assert response.json()["score"] == 100
    assert response.json()["passed"] is True

    history = client.get(
        f"{TOPIC}/attempts"
    ).json()

    assert len(history) == 1

    payload = correct_payload()

    first_answer = payload["answers"][0]
    first_answer["selected_option"] = (
        first_answer["selected_option"] + 1
    ) % 3

    response = client.post(
        f"{TOPIC}/attempts",
        json=payload,
    )

    assert response.json()["score"] == 66
    assert response.json()["passed"] is True

    first = client.post(
        f"{TOPIC}/theory/complete"
    )
    second = client.post(
        f"{TOPIC}/theory/complete"
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()

    card = client.get(TOPIC).json()

    assert card["best_score"] == 100
    assert card["attempts_count"] == 2
    assert card["theory_completed"] is True
    assert card["quiz_passed"] is True


@pytest.mark.parametrize(
    "case",
    [
        "score",
        "user",
        "duplicate",
        "missing",
        "foreign",
        "option",
        "boolean",
    ],
)
def test_invalid_submission(client, case):
    data = correct_payload()

    if case == "score":
        data["score"] = 100

    elif case == "user":
        data["user_id"] = 1

    elif case == "duplicate":
        data["answers"].append(
            dict(data["answers"][0])
        )

    elif case == "missing":
        data["answers"].pop()

    elif case == "foreign":
        foreign = client.get(
            f"{BASE}/xss/quiz"
        ).json()["questions"][0]["id"]

        data["answers"][0]["question_id"] = foreign

    elif case == "option":
        data["answers"][0]["selected_option"] = 9

    else:
        data["answers"][0]["selected_option"] = True

    response = client.post(
        f"{TOPIC}/attempts",
        json=data,
    )

    assert response.status_code == 422

    history = client.get(
        f"{TOPIC}/attempts"
    ).json()

    assert history == []


def test_history_is_private(client):
    response = client.post(
        f"{TOPIC}/attempts",
        json=correct_payload(),
    )

    assert response.status_code == 201

    with TestClient(
        app,
        base_url="https://testserver",
        headers=HEADERS,
    ) as other:
        sign_in(other)

        assert other.get(
            f"{TOPIC}/attempts"
        ).json() == []

        assert other.get(
            TOPIC
        ).json()["best_score"] is None


def test_learning_requires_authentication():
    with TestClient(
        app,
        base_url="https://testserver",
    ) as guest:
        for path in (
            BASE,
            TOPIC,
            f"{TOPIC}/quiz",
            f"{TOPIC}/attempts",
        ):
            assert guest.get(path).status_code == 401


def test_learning_csrf(client):
    response = client.post(
        f"{TOPIC}/attempts",
        json=correct_payload(),
        headers={
            "X-DefendCode-Request": "",
        },
    )

    assert response.status_code == 403


def test_quiz_rate_limit(client):
    data = correct_payload()

    for _ in range(10):
        response = client.post(
            f"{TOPIC}/attempts",
            json=data,
        )

        assert response.status_code == 201

    response = client.post(
        f"{TOPIC}/attempts",
        json=data,
    )

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_seed_is_repeatable(client):
    with SessionLocal.begin() as db:
        assert seed_learning(db) == 0
        assert seed_learning(db) == 0