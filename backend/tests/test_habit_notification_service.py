from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Habit, HabitCompletion, Notification
from backend.app.services.habit_notification import (
    HabitNotificationHabitNotFoundError,
    HabitNotificationService,
    HabitNotificationTimeError,
    HabitNotificationTimezoneError,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = TestingSessionLocal()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def create_habit(
    db_session: Session,
    **overrides,
) -> Habit:
    values = {
        "user_id": 1,
        "title": "Exercise",
        "status": "active",
        "frequency": "daily",
        "schedule_mode": "fixed",
        "target_count": 1,
        "days_of_week": [],
        "start_date": date(2026, 6, 23),
        "timezone": "Asia/Kolkata",
        "reminder_times": ["07:00:00"],
    }
    values.update(overrides)

    habit = Habit(**values)
    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    return habit


def utc_time(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
) -> datetime:
    return datetime(
        year,
        month,
        day,
        hour,
        minute,
        tzinfo=UTC,
    )


def test_daily_habit_notification_converts_local_time_to_utc(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 6, 23),
    )

    notification = db_session.scalar(
        select(Notification).where(
            Notification.id
            == result.created_notification_ids[0]
        )
    )

    assert result.created_count == 1
    assert notification is not None
    assert notification.source_habit_id == habit.id
    assert notification.notification_type == "habit"
    assert notification.notification_channel == "in_app"
    assert notification.scheduled_for == datetime(
        2026,
        6,
        23,
        1,
        30,
    )


def test_multiple_reminder_times_create_multiple_notifications(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        reminder_times=[
            "07:00:00",
            "12:00:00",
            "20:00:00",
        ],
    )
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 6, 23),
    )

    assert result.created_count == 3

    notifications = (
        db_session.execute(
            select(Notification)
            .where(Notification.source_habit_id == habit.id)
            .order_by(Notification.scheduled_for.asc())
        )
        .scalars()
        .all()
    )

    assert [notification.scheduled_for for notification in notifications] == [
        datetime(2026, 6, 23, 1, 30),
        datetime(2026, 6, 23, 6, 30),
        datetime(2026, 6, 23, 14, 30),
    ]


def test_repeated_scheduling_does_not_create_duplicates(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitNotificationService(db=db_session)
    execution = utc_time(2026, 6, 23)

    first = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=execution,
    )
    second = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=execution,
    )

    notifications = (
        db_session.execute(
            select(Notification).where(
                Notification.source_habit_id == habit.id
            )
        )
        .scalars()
        .all()
    )

    assert first.created_count == 1
    assert second.created_count == 0
    assert second.existing_count == 1
    assert len(notifications) == 1


def test_fixed_weekly_habit_uses_configured_weekdays(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="weekly",
        schedule_mode="fixed",
        target_count=3,
        days_of_week=[0, 2, 4],
        start_date=date(2026, 6, 22),
    )
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 6, 22),
    )

    assert result.created_count == 3


def test_flexible_weekly_habit_uses_period_end_date(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="weekly",
        schedule_mode="flexible",
        target_count=3,
        days_of_week=[],
        start_date=date(2026, 6, 22),
    )
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 6, 22),
    )

    notification = db_session.scalar(
        select(Notification).where(
            Notification.id
            == result.created_notification_ids[0]
        )
    )

    assert result.created_count == 1
    assert notification is not None
    assert notification.scheduled_for == datetime(
        2026,
        6,
        28,
        1,
        30,
    )


def test_monthly_last_day_policy_resolves_due_date(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="last_day",
        start_date=date(2026, 2, 1),
    )
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 2, 1),
    )

    notification = db_session.scalar(
        select(Notification).where(
            Notification.id
            == result.created_notification_ids[0]
        )
    )

    assert notification is not None
    assert notification.scheduled_for == datetime(
        2026,
        2,
        28,
        1,
        30,
    )


def test_completed_period_suppresses_and_archives_future_notifications(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        reminder_times=[
            "07:00:00",
            "12:00:00",
            "20:00:00",
        ],
    )
    service = HabitNotificationService(db=db_session)

    first = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 6, 23),
    )

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 23),
        period_end=date(2026, 6, 23),
        status="completed",
        completion_count=1,
        target_count_snapshot=1,
        completed_at=datetime(2026, 6, 23, 2, 0),
    )
    db_session.add(completion)
    db_session.commit()

    second = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(
            2026,
            6,
            23,
            hour=2,
        ),
    )

    notifications = (
        db_session.execute(
            select(Notification)
            .where(Notification.source_habit_id == habit.id)
            .order_by(Notification.scheduled_for.asc())
        )
        .scalars()
        .all()
    )

    assert first.created_count == 3
    assert second.suppressed is True
    assert second.archived_count == 2
    assert [notification.status for notification in notifications] == [
        "pending",
        "archived",
        "archived",
    ]


def test_monthly_skip_period_suppresses_notifications(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="skip",
        start_date=date(2026, 2, 1),
    )
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 2, 1),
    )

    assert result.suppressed is True
    assert result.created_count == 0


def test_past_reminder_time_is_skipped(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(
            2026,
            6,
            23,
            hour=3,
        ),
    )

    assert result.created_count == 0
    assert result.skipped_past_schedules == 1


def test_habit_without_reminder_times_creates_nothing(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        reminder_times=[],
    )
    service = HabitNotificationService(db=db_session)

    result = service.schedule_habit_notifications(
        habit_id=habit.id,
        execution_time=utc_time(2026, 6, 23),
    )

    assert result.created_count == 0
    assert result.existing_count == 0


def test_invalid_reminder_time_raises_error(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        reminder_times=["not-a-time"],
    )
    service = HabitNotificationService(db=db_session)

    with pytest.raises(HabitNotificationTimeError):
        service.schedule_habit_notifications(
            habit_id=habit.id,
            execution_time=utc_time(2026, 6, 23),
        )


def test_invalid_timezone_raises_error(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        timezone="Invalid/Timezone",
    )
    service = HabitNotificationService(db=db_session)

    with pytest.raises(HabitNotificationTimezoneError):
        service.schedule_habit_notifications(
            habit_id=habit.id,
            execution_time=utc_time(2026, 6, 23),
        )


def test_missing_habit_raises_error(
    db_session: Session,
) -> None:
    service = HabitNotificationService(db=db_session)

    with pytest.raises(
        HabitNotificationHabitNotFoundError
    ):
        service.schedule_habit_notifications(
            habit_id=999,
            execution_time=utc_time(2026, 6, 23),
        )