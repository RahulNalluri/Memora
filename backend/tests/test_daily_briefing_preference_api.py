from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import EmailAccount, User
from backend.app.db.session import get_db
from backend.app.main import app


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = session_factory()
    seed_default_user(db)
    db.add(
        User(
            id=2,
            email="user2@memora.local",
            display_name="User Two",
            role="user",
        )
    )
    db.commit()

    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> TestClient:
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = lambda: 1

    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def create_email_account(
    db: Session,
    *,
    user_id: int = 1,
    status: str = "active",
) -> EmailAccount:
    account = EmailAccount(
        user_id=user_id,
        provider="gmail",
        email_address=f"user{user_id}-{status}@example.com",
        display_name=f"User {user_id} Gmail",
        status=status,
        archived_at=(
            datetime(2026, 7, 1)
            if status == "archived"
            else None
        ),
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


def preference_payload(
    *,
    account_ids: list[int] | None = None,
) -> dict:
    return {
        "delivery_time": "07:00:00",
        "timezone": "Asia/Kolkata",
        "schedule_type": "daily",
        "enabled": True,
        "notification_channel": "in_app",
        "selected_email_account_ids": account_ids or [],
    }


def test_create_and_get_daily_briefing_preference(
    client: TestClient,
    db_session: Session,
) -> None:
    account = create_email_account(db_session)

    create_response = client.post(
        "/daily-briefings/preferences",
        json=preference_payload(account_ids=[account.id]),
    )

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["user_id"] == 1
    assert created["delivery_time"] == "07:00:00"
    assert created["timezone"] == "Asia/Kolkata"
    assert created["enabled"] is True
    assert created["next_run_at"] is not None
    assert created["selected_email_accounts"] == [
        {
            "id": account.id,
            "provider": "gmail",
            "email_address": account.email_address,
            "display_name": account.display_name,
            "status": "active",
        }
    ]

    get_response = client.get("/daily-briefings/preferences")

    assert get_response.status_code == 200
    assert get_response.json()["id"] == created["id"]


def test_create_daily_briefing_preference_rejects_duplicate(
    client: TestClient,
) -> None:
    assert client.post(
        "/daily-briefings/preferences",
        json=preference_payload(),
    ).status_code == 201

    response = client.post(
        "/daily-briefings/preferences",
        json=preference_payload(),
    )

    assert response.status_code == 409
    assert "already exist" in response.json()["detail"]


def test_get_daily_briefing_preference_returns_404_when_missing(
    client: TestClient,
) -> None:
    response = client.get("/daily-briefings/preferences")

    assert response.status_code == 404


def test_update_daily_briefing_preference(
    client: TestClient,
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    client.post(
        "/daily-briefings/preferences",
        json=preference_payload(account_ids=[account.id]),
    )

    response = client.patch(
        "/daily-briefings/preferences",
        json={
            "delivery_time": "08:30:00",
            "schedule_type": "weekdays",
            "notification_channel": "push",
            "selected_email_account_ids": [],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["delivery_time"] == "08:30:00"
    assert payload["schedule_type"] == "weekdays"
    assert payload["notification_channel"] == "push"
    assert payload["selected_email_accounts"] == []


def test_pause_and_resume_daily_briefing_preference(
    client: TestClient,
) -> None:
    client.post(
        "/daily-briefings/preferences",
        json=preference_payload(),
    )

    pause_response = client.post(
        "/daily-briefings/preferences/pause"
    )

    assert pause_response.status_code == 200
    assert pause_response.json()["enabled"] is False
    assert pause_response.json()["next_run_at"] is None

    resume_response = client.post(
        "/daily-briefings/preferences/resume"
    )

    assert resume_response.status_code == 200
    assert resume_response.json()["enabled"] is True
    assert resume_response.json()["next_run_at"] is not None


def test_create_preference_rejects_unusable_gmail_account(
    client: TestClient,
    db_session: Session,
) -> None:
    account = create_email_account(db_session, status="paused")

    response = client.post(
        "/daily-briefings/preferences",
        json=preference_payload(account_ids=[account.id]),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Selected Gmail accounts must be active."
    )


def test_create_preference_rejects_non_ist_timezone(
    client: TestClient,
) -> None:
    payload = preference_payload()
    payload["timezone"] = "UTC"

    response = client.post(
        "/daily-briefings/preferences",
        json=payload,
    )

    assert response.status_code == 422


def test_daily_briefing_preference_is_scoped_to_authenticated_user(
    client: TestClient,
) -> None:
    assert client.post(
        "/daily-briefings/preferences",
        json=preference_payload(),
    ).status_code == 201

    app.dependency_overrides[get_current_user_id] = lambda: 2
    response = client.get("/daily-briefings/preferences")

    assert response.status_code == 404


def test_update_preference_returns_404_when_missing(
    client: TestClient,
) -> None:
    response = client.patch(
        "/daily-briefings/preferences",
        json={"delivery_time": "08:00:00"},
    )

    assert response.status_code == 404
