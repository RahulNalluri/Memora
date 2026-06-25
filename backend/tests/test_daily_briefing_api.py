from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.schemas.daily_briefing import DailyBriefingSection
from backend.app.services.daily_briefing import DailyBriefingService


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={
            "check_same_thread": False,
        },
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)

    testing_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = testing_session()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(db_session: Session) -> TestClient:
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def create_generated_briefing(
    db_session: Session,
    *,
    briefing_date: date = date(2026, 6, 25),
):
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=briefing_date,
        sections=[
            DailyBriefingSection(
                section_type="tasks",
                title="Pending Work",
                items=[],
                summary="No pending tasks.",
            )
        ],
        source_counts={"tasks": 0},
        user_id=1,
    )

    return service.mark_generated(
        briefing_id=briefing.id,
        generated_text="Your day looks clear.",
        user_id=1,
    )


def test_list_daily_briefings_returns_briefings(
    client: TestClient,
    db_session: Session,
) -> None:
    briefing = create_generated_briefing(db_session)

    response = client.get("/daily-briefings")

    assert response.status_code == 200
    payload = response.json()

    assert len(payload) == 1
    assert payload[0]["id"] == briefing.id
    assert payload[0]["status"] == "generated"


def test_list_daily_briefings_rejects_invalid_status(
    client: TestClient,
) -> None:
    response = client.get(
        "/daily-briefings",
        params={"status": "deleted"},
    )

    assert response.status_code == 400


def test_get_today_daily_briefing_returns_existing(
    client: TestClient,
    db_session: Session,
) -> None:
    briefing = create_generated_briefing(
        db_session,
        briefing_date=date(2026, 6, 25),
    )

    response = client.get(
        "/daily-briefings/today",
        params={"briefing_date": "2026-06-25"},
    )

    assert response.status_code == 200
    assert response.json()["id"] == briefing.id


def test_get_today_daily_briefing_returns_404_when_missing(
    client: TestClient,
) -> None:
    response = client.get(
        "/daily-briefings/today",
        params={"briefing_date": "2026-06-25"},
    )

    assert response.status_code == 404


def test_get_daily_briefing_returns_briefing(
    client: TestClient,
    db_session: Session,
) -> None:
    briefing = create_generated_briefing(db_session)

    response = client.get(f"/daily-briefings/{briefing.id}")

    assert response.status_code == 200
    assert response.json()["id"] == briefing.id


def test_get_daily_briefing_returns_404_for_missing(
    client: TestClient,
) -> None:
    response = client.get("/daily-briefings/999")

    assert response.status_code == 404


def test_archive_daily_briefing(
    client: TestClient,
    db_session: Session,
) -> None:
    briefing = create_generated_briefing(db_session)

    response = client.patch(
        f"/daily-briefings/{briefing.id}/archive"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "archived"


def test_archive_daily_briefing_returns_404_for_missing(
    client: TestClient,
) -> None:
    response = client.patch("/daily-briefings/999/archive")

    assert response.status_code == 404