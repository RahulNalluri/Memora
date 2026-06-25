from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import DailyBriefing


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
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


def test_daily_briefing_table_can_be_created(
    db_session: Session,
) -> None:
    briefing = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="draft",
    )

    db_session.add(briefing)
    db_session.commit()
    db_session.refresh(briefing)

    assert briefing.id is not None
    assert briefing.sections == []
    assert briefing.source_counts == {}
    assert briefing.briefing_metadata == {}


def test_daily_briefing_rejects_empty_title(
    db_session: Session,
) -> None:
    briefing = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title=" ",
        status="draft",
    )

    db_session.add(briefing)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_daily_briefing_rejects_duplicate_user_date(
    db_session: Session,
) -> None:
    first = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="draft",
    )
    second = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing Again",
        status="draft",
    )

    db_session.add_all([first, second])

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_generated_status_requires_generated_at(
    db_session: Session,
) -> None:
    briefing = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="generated",
        generated_text="You have two tasks today.",
    )

    db_session.add(briefing)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_failed_status_requires_error_message(
    db_session: Session,
) -> None:
    briefing = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="failed",
    )

    db_session.add(briefing)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_archived_status_requires_archived_at(
    db_session: Session,
) -> None:
    briefing = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="archived",
    )

    db_session.add(briefing)

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_generated_briefing_can_be_saved(
    db_session: Session,
) -> None:
    briefing = DailyBriefing(
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="generated",
        sections=[
            {
                "section_type": "tasks",
                "title": "Tasks",
                "items": [],
            }
        ],
        generated_text="You have two tasks today.",
        source_counts={"tasks": 2},
        generated_at=datetime(2026, 6, 25, 7, 0),
    )

    db_session.add(briefing)
    db_session.commit()
    db_session.refresh(briefing)
    
    assert briefing.id is not None
    assert briefing.status == "generated"
    assert briefing.generated_at == datetime(2026, 6, 25, 7, 0)
    assert briefing.source_counts == {"tasks": 2}