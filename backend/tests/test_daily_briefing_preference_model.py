from datetime import datetime, time

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import (
    DailyBriefingPreference,
    EmailAccount,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    db = session_factory()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def create_email_account(db: Session) -> EmailAccount:
    account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="user@example.com",
        status="active",
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


def test_preference_stores_schedule_and_selected_accounts(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    preference = DailyBriefingPreference(
        user_id=1,
        delivery_time=time(7, 0),
        timezone="Asia/Kolkata",
        schedule_type="daily",
        enabled=True,
        notification_channel="in_app",
        next_run_at=datetime(2026, 7, 20, 1, 30),
        selected_email_accounts=[account],
    )
    db_session.add(preference)
    db_session.commit()
    db_session.refresh(preference)

    assert preference.id is not None
    assert preference.delivery_time == time(7, 0)
    assert preference.selected_email_accounts == [account]
    assert preference.user.daily_briefing_preference is preference


def test_preference_rejects_duplicate_user(
    db_session: Session,
) -> None:
    db_session.add_all(
        [
            DailyBriefingPreference(
                user_id=1,
                delivery_time=time(7, 0),
                timezone="Asia/Kolkata",
                schedule_type="daily",
                notification_channel="in_app",
            ),
            DailyBriefingPreference(
                user_id=1,
                delivery_time=time(8, 0),
                timezone="Asia/Kolkata",
                schedule_type="weekdays",
                notification_channel="in_app",
            ),
        ]
    )

    with pytest.raises(IntegrityError):
        db_session.commit()


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("schedule_type", "monthly"),
        ("notification_channel", "whatsapp"),
        ("timezone", " "),
    ],
)
def test_preference_rejects_invalid_database_values(
    db_session: Session,
    field_name: str,
    value: str,
) -> None:
    values = {
        "user_id": 1,
        "delivery_time": time(7, 0),
        "timezone": "Asia/Kolkata",
        "schedule_type": "daily",
        "notification_channel": "in_app",
        field_name: value,
    }
    db_session.add(DailyBriefingPreference(**values))

    with pytest.raises(IntegrityError):
        db_session.commit()


def test_email_account_can_be_removed_from_preference(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    preference = DailyBriefingPreference(
        user_id=1,
        delivery_time=time(7, 0),
        timezone="Asia/Kolkata",
        schedule_type="daily",
        notification_channel="in_app",
        selected_email_accounts=[account],
    )
    db_session.add(preference)
    db_session.commit()

    preference.selected_email_accounts.clear()
    db_session.commit()

    saved = db_session.scalar(select(DailyBriefingPreference))
    assert saved is not None
    assert saved.selected_email_accounts == []
