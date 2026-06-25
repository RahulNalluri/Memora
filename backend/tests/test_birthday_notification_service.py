from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Birthday, Notification
from backend.app.services.birthday import BirthdayService
from backend.app.services.birthday_notification import (
    BirthdayNotificationNotFoundError,
    BirthdayNotificationScheduleError,
    BirthdayNotificationService,
    BirthdayNotificationTimezoneError,
)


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

class NoopBirthdayNotificationService:
    def schedule_birthday_notifications(self, *args, **kwargs):
        return None

    def archive_future_notifications(self, *args, **kwargs):
        return []


def create_birthday(
    db_session: Session,
    **overrides,
) -> Birthday:
    values = {
        "name": "Rahul",
        "birth_month": 7,
        "birth_day": 10,
        "birth_year": 1990,
        "relationship": "Friend",
        "timezone": "Asia/Kolkata",
        "reminder_days_before": [7, 1, 0],
        "reminder_time": time(9, 0),
        "user_id": 1,
    }
    values.update(overrides)

    return BirthdayService(
        db=db_session,
        birthday_notification_service=NoopBirthdayNotificationService(),
    ).create_birthday(**values)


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


def test_birthday_notification_converts_local_time_to_utc(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayNotificationService(db=db_session)

    result = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 7, 1),
    )

    notifications = (
        db_session.execute(
            select(Notification)
            .where(Notification.source_birthday_id == birthday.id)
            .order_by(Notification.scheduled_for.asc())
        )
        .scalars()
        .all()
    )

    assert result.created_count == 3
    assert [notification.scheduled_for for notification in notifications] == [
        datetime(2026, 7, 3, 3, 30),
        datetime(2026, 7, 9, 3, 30),
        datetime(2026, 7, 10, 3, 30),
    ]
    assert notifications[0].notification_type == "birthday"
    assert notifications[0].notification_channel == "in_app"
    assert notifications[0].source_birthday_id == birthday.id


def test_birthday_notification_metadata_includes_occurrence_year(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayNotificationService(db=db_session)

    result = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 7, 1),
    )

    notification = db_session.scalar(
        select(Notification).where(
            Notification.id == result.created_notification_ids[0]
        )
    )

    assert notification is not None
    assert notification.notification_metadata["birthday_id"] == birthday.id
    assert notification.notification_metadata["birthday_date"] == "2026-07-10"
    assert notification.notification_metadata["occurrence_year"] == 2026
    assert notification.notification_metadata["timezone"] == "Asia/Kolkata"


def test_repeated_birthday_scheduling_does_not_create_duplicates(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayNotificationService(db=db_session)
    execution = utc_time(2026, 7, 1)

    first = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=execution,
    )
    second = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=execution,
    )

    notifications = (
        db_session.execute(
            select(Notification).where(
                Notification.source_birthday_id == birthday.id
            )
        )
        .scalars()
        .all()
    )

    assert first.created_count == 3
    assert second.created_count == 0
    assert second.existing_count == 3
    assert len(notifications) == 3


def test_birthday_notification_skips_past_reminder_schedules(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayNotificationService(db=db_session)

    result = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 7, 9, 4, 0),
    )

    notifications = (
        db_session.execute(
            select(Notification).where(
                Notification.source_birthday_id == birthday.id
            )
        )
        .scalars()
        .all()
    )

    assert result.created_count == 1
    assert result.skipped_past_schedules == 2
    assert len(notifications) == 1
    assert notifications[0].scheduled_for == datetime(2026, 7, 10, 3, 30)


def test_birthday_notification_uses_configurable_channel(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        reminder_days_before=[0],
    )
    service = BirthdayNotificationService(db=db_session)

    result = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 7, 1),
        notification_channel="system",
    )

    notification = db_session.scalar(
        select(Notification).where(
            Notification.id == result.created_notification_ids[0]
        )
    )

    assert notification is not None
    assert notification.notification_channel == "system"


def test_leap_day_birthday_respects_march_first_policy(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        name="Leap",
        birth_month=2,
        birth_day=29,
        birth_year=2004,
        leap_day_policy="march_1",
        reminder_days_before=[0],
    )
    service = BirthdayNotificationService(db=db_session)

    result = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 2, 20),
    )

    notification = db_session.scalar(
        select(Notification).where(
            Notification.id == result.created_notification_ids[0]
        )
    )

    assert notification is not None
    assert notification.scheduled_for == datetime(2026, 3, 1, 3, 30)
    assert notification.notification_metadata["birthday_date"] == "2026-03-01"
    assert notification.notification_metadata["turning_age"] == 22


def test_archived_birthday_suppresses_and_archives_future_notifications(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayNotificationService(db=db_session)

    first = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 7, 1),
    )

    birthday.status = "archived"
    birthday.archived_at = datetime(2026, 7, 2)
    db_session.commit()

    second = service.schedule_birthday_notifications(
        birthday_id=birthday.id,
        execution_time=utc_time(2026, 7, 2),
    )

    notifications = (
        db_session.execute(
            select(Notification)
            .where(Notification.source_birthday_id == birthday.id)
            .order_by(Notification.scheduled_for.asc())
        )
        .scalars()
        .all()
    )

    assert first.created_count == 3
    assert second.suppressed is True
    assert second.archived_count == 3
    assert [notification.status for notification in notifications] == [
        "archived",
        "archived",
        "archived",
    ]




def test_missing_birthday_raises_error(
    db_session: Session,
) -> None:
    service = BirthdayNotificationService(db=db_session)

    with pytest.raises(BirthdayNotificationNotFoundError):
        service.schedule_birthday_notifications(
            birthday_id=999,
            execution_time=utc_time(2026, 7, 1),
        )


def test_schedule_all_birthdays_processes_active_birthdays(
    db_session: Session,
) -> None:
    active = create_birthday(
        db_session,
        name="Active",
        birth_day=10,
        reminder_days_before=[0],
    )
    archived = create_birthday(
        db_session,
        name="Archived",
        birth_day=11,
        reminder_days_before=[0],
    )
    archived.status = "archived"
    archived.archived_at = datetime(2026, 7, 1)
    db_session.commit()

    service = BirthdayNotificationService(db=db_session)

    result = service.schedule_all_birthdays(
        execution_time=utc_time(2026, 7, 1),
        user_id=1,
    )

    assert result.processed_birthday_ids == [active.id]
    assert result.created_count == 1
    assert result.failed_count == 0


def test_schedule_all_birthdays_supports_cursor_pagination(
    db_session: Session,
) -> None:
    first = create_birthday(
        db_session,
        name="First",
        birth_day=10,
        reminder_days_before=[0],
    )
    second = create_birthday(
        db_session,
        name="Second",
        birth_day=11,
        reminder_days_before=[0],
    )
    third = create_birthday(
        db_session,
        name="Third",
        birth_day=12,
        reminder_days_before=[0],
    )

    service = BirthdayNotificationService(db=db_session)

    first_batch = service.schedule_all_birthdays(
        execution_time=utc_time(2026, 7, 1),
        limit=2,
        user_id=1,
    )
    second_batch = service.schedule_all_birthdays(
        execution_time=utc_time(2026, 7, 1),
        limit=2,
        after_birthday_id=first_batch.next_cursor,
        user_id=1,
    )

    assert first_batch.processed_birthday_ids == [
        first.id,
        second.id,
    ]
    assert first_batch.next_cursor == second.id
    assert second_batch.processed_birthday_ids == [
        third.id,
    ]
    assert second_batch.next_cursor is None