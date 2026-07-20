from datetime import UTC, datetime, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import EmailAccount, User
from backend.app.services.daily_briefing_preference import (
    DailyBriefingPreferenceNotFoundError,
    DailyBriefingPreferenceService,
    DuplicateDailyBriefingPreferenceError,
    InvalidDailyBriefingEmailAccountError,
    InvalidDailyBriefingPreferenceError,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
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


def create_account(
    db: Session,
    *,
    user_id: int = 1,
    provider: str = "gmail",
    status: str = "active",
    email_address: str | None = None,
) -> EmailAccount:
    account = EmailAccount(
        user_id=user_id,
        provider=provider,
        email_address=(
            email_address
            or f"user{user_id}-{provider}-{status}@example.com"
        ),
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


def test_create_preference_schedules_same_day_in_ist(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)

    preference = service.create_preference(
        delivery_time=time(7, 0),
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
        user_id=1,
    )

    assert preference.timezone == "Asia/Kolkata"
    assert preference.next_run_at == datetime(2026, 7, 20, 1, 30)


def test_create_preference_schedules_next_day_after_cutoff(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)

    preference = service.create_preference(
        delivery_time=time(7, 0),
        reference_time=datetime(2026, 7, 20, 2, 0, tzinfo=UTC),
        user_id=1,
    )

    assert preference.next_run_at == datetime(2026, 7, 21, 1, 30)


def test_weekday_schedule_skips_weekend(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)

    next_run = service.calculate_next_run(
        delivery_time=time(7, 0),
        schedule_type="weekdays",
        reference_time=datetime(2026, 7, 24, 2, 0, tzinfo=UTC),
    )

    assert next_run == datetime(2026, 7, 27, 1, 30)


def test_create_preference_stores_selected_gmail_accounts(
    db_session: Session,
) -> None:
    account = create_account(db_session)
    service = DailyBriefingPreferenceService(db_session)

    preference = service.create_preference(
        delivery_time=time(7, 0),
        selected_email_account_ids=[account.id],
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
        user_id=1,
    )

    assert [item.id for item in preference.selected_email_accounts] == [
        account.id
    ]


def test_create_preference_rejects_duplicate_setup(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)
    service.create_preference(
        delivery_time=time(7, 0),
        user_id=1,
    )

    with pytest.raises(DuplicateDailyBriefingPreferenceError):
        service.create_preference(
            delivery_time=time(8, 0),
            user_id=1,
        )


def test_create_preference_rejects_non_ist_timezone(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)

    with pytest.raises(
        InvalidDailyBriefingPreferenceError,
        match="timezone must be Asia/Kolkata",
    ):
        service.create_preference(
            delivery_time=time(7, 0),
            timezone="UTC",
            user_id=1,
        )


def test_create_preference_rejects_another_users_account(
    db_session: Session,
) -> None:
    account = create_account(db_session, user_id=2)
    service = DailyBriefingPreferenceService(db_session)

    with pytest.raises(
        InvalidDailyBriefingEmailAccountError,
        match="not found for this user",
    ):
        service.create_preference(
            delivery_time=time(7, 0),
            selected_email_account_ids=[account.id],
            user_id=1,
        )


@pytest.mark.parametrize(
    ("provider", "status", "message"),
    [
        ("manual", "active", "support Gmail accounts only"),
        ("gmail", "paused", "must be active"),
        ("gmail", "disconnected", "must be active"),
        ("gmail", "archived", "must be active"),
    ],
)
def test_create_preference_rejects_unusable_accounts(
    db_session: Session,
    provider: str,
    status: str,
    message: str,
) -> None:
    account = create_account(
        db_session,
        provider=provider,
        status=status,
    )
    service = DailyBriefingPreferenceService(db_session)

    with pytest.raises(
        InvalidDailyBriefingEmailAccountError,
        match=message,
    ):
        service.create_preference(
            delivery_time=time(7, 0),
            selected_email_account_ids=[account.id],
            user_id=1,
        )


def test_update_preference_changes_schedule_and_clears_accounts(
    db_session: Session,
) -> None:
    account = create_account(db_session)
    service = DailyBriefingPreferenceService(db_session)
    service.create_preference(
        delivery_time=time(7, 0),
        selected_email_account_ids=[account.id],
        user_id=1,
    )

    preference = service.update_preference(
        delivery_time=time(8, 0),
        schedule_type="weekdays",
        selected_email_account_ids=[],
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
        user_id=1,
    )

    assert preference.delivery_time == time(8, 0)
    assert preference.schedule_type == "weekdays"
    assert preference.next_run_at == datetime(2026, 7, 20, 2, 30)
    assert preference.selected_email_accounts == []


def test_update_preference_rejects_empty_change(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)
    service.create_preference(delivery_time=time(7, 0), user_id=1)

    with pytest.raises(
        InvalidDailyBriefingPreferenceError,
        match="At least one preference field is required",
    ):
        service.update_preference(user_id=1)


def test_pause_and_resume_preference(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)
    service.create_preference(delivery_time=time(7, 0), user_id=1)

    paused = service.pause_preference(user_id=1)
    resumed = service.resume_preference(
        user_id=1,
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
    )

    assert paused.id == resumed.id
    assert resumed.enabled is True
    assert resumed.next_run_at == datetime(2026, 7, 20, 1, 30)


def test_mark_generated_advances_next_run(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)
    service.create_preference(delivery_time=time(7, 0), user_id=1)
    generated_at = datetime(2026, 7, 20, 1, 30, tzinfo=UTC)

    preference = service.mark_generated(
        generated_at=generated_at,
        user_id=1,
    )

    assert preference.last_generated_at == datetime(2026, 7, 20, 1, 30)
    assert preference.next_run_at == datetime(2026, 7, 21, 1, 30)


def test_list_due_preferences_filters_and_pages(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)
    first = service.create_preference(
        delivery_time=time(7, 0),
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
        user_id=1,
    )
    second = service.create_preference(
        delivery_time=time(7, 0),
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
        user_id=2,
    )
    execution_time = datetime(2026, 7, 20, 1, 30, tzinfo=UTC)

    first_page = service.list_due_preferences(
        execution_time=execution_time,
        limit=1,
    )
    second_page = service.list_due_preferences(
        execution_time=execution_time,
        after_preference_id=first.id,
        limit=1,
    )

    assert [item.id for item in first_page] == [first.id]
    assert [item.id for item in second_page] == [second.id]


def test_missing_preference_raises_error(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)

    with pytest.raises(DailyBriefingPreferenceNotFoundError):
        service.pause_preference(user_id=1)


def test_read_model_presents_next_run_in_ist(
    db_session: Session,
) -> None:
    service = DailyBriefingPreferenceService(db_session)
    preference = service.create_preference(
        delivery_time=time(7, 0),
        reference_time=datetime(2026, 7, 20, 0, 0, tzinfo=UTC),
        user_id=1,
    )

    read_model = service.to_read_model(preference)

    assert read_model.next_run_at.isoformat() == (
        "2026-07-20T07:00:00+05:30"
    )
