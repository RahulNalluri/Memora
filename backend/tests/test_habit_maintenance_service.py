from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Habit, HabitCompletion, User
from backend.app.services.habit_maintenance import (
    HabitMaintenanceHabitNotFoundError,
    HabitMaintenanceService,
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


def execution_time(
    year: int,
    month: int,
    day: int,
) -> datetime:
    return datetime(
        year,
        month,
        day,
        0,
        0,
        tzinfo=UTC,
    )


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
        "start_date": date(2026, 6, 21),
        "timezone": "Asia/Kolkata",
        "reminder_times": [],
    }
    values.update(overrides)

    habit = Habit(**values)
    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    return habit


def test_process_habit_creates_periods_and_marks_overdue_missed(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitMaintenanceService(db=db_session)

    result = service.process_habit(
        habit_id=habit.id,
        execution_time=execution_time(2026, 6, 23),
        user_id=1,
    )

    completions = (
        db_session.execute(
            select(HabitCompletion)
            .where(HabitCompletion.habit_id == habit.id)
            .order_by(HabitCompletion.period_start.asc())
        )
        .scalars()
        .all()
    )

    assert result.processed_habit_ids == [habit.id]
    assert result.created_count == 3
    assert result.missed_count == 2
    assert result.refreshed_habit_ids == [habit.id]

    assert [completion.status for completion in completions] == [
        "missed",
        "missed",
        "pending",
    ]


def test_process_habit_is_idempotent(db_session: Session) -> None:
    habit = create_habit(db_session)
    service = HabitMaintenanceService(db=db_session)
    now = execution_time(2026, 6, 23)

    first = service.process_habit(
        habit_id=habit.id,
        execution_time=now,
        user_id=1,
    )
    second = service.process_habit(
        habit_id=habit.id,
        execution_time=now,
        user_id=1,
    )

    completions = (
        db_session.execute(
            select(HabitCompletion).where(
                HabitCompletion.habit_id == habit.id
            )
        )
        .scalars()
        .all()
    )

    assert first.created_count == 3
    assert second.created_count == 0
    assert second.missed_count == 0
    assert len(completions) == 3


def test_process_habit_repairs_pending_record_that_met_target(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 23),
        target_count=2,
    )
    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 23),
        period_end=date(2026, 6, 23),
        status="pending",
        completion_count=2,
        target_count_snapshot=2,
    )
    db_session.add(completion)
    db_session.commit()
    db_session.refresh(completion)

    service = HabitMaintenanceService(db=db_session)
    result = service.process_habit(
        habit_id=habit.id,
        execution_time=execution_time(2026, 6, 23),
        user_id=1,
    )

    db_session.refresh(completion)

    assert result.repaired_completion_ids == [completion.id]
    assert completion.status == "completed"
    assert completion.completed_at is not None


def test_process_habit_creates_monthly_skipped_period(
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
    service = HabitMaintenanceService(db=db_session)

    result = service.process_habit(
        habit_id=habit.id,
        execution_time=execution_time(2026, 2, 15),
        user_id=1,
    )

    completion = db_session.scalar(
        select(HabitCompletion).where(
            HabitCompletion.habit_id == habit.id
        )
    )

    assert completion is not None
    assert completion.status == "skipped"
    assert result.created_skipped_ids == [completion.id]
    assert result.missed_count == 0


def test_process_habit_preserves_completed_period_and_refreshes_streak(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 22),
    )
    completed = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 22),
        status="completed",
        completion_count=1,
        target_count_snapshot=1,
        completed_at=datetime.now(UTC).replace(tzinfo=None),
    )
    db_session.add(completed)
    db_session.commit()

    service = HabitMaintenanceService(db=db_session)
    service.process_habit(
        habit_id=habit.id,
        execution_time=execution_time(2026, 6, 23),
        user_id=1,
    )

    db_session.refresh(habit)
    db_session.refresh(completed)

    assert completed.status == "completed"
    assert habit.current_streak == 1
    assert habit.longest_streak == 1
    assert habit.total_completions == 1


def test_batch_processes_only_active_habits(
    db_session: Session,
) -> None:
    active = create_habit(
        db_session,
        title="Active",
        start_date=date(2026, 6, 23),
    )
    create_habit(
        db_session,
        title="Paused",
        status="paused",
        start_date=date(2026, 6, 23),
    )
    create_habit(
        db_session,
        title="Archived",
        status="archived",
        start_date=date(2026, 6, 23),
    )

    service = HabitMaintenanceService(db=db_session)
    result = service.process_active_habits(
        execution_time=execution_time(2026, 6, 23),
    )

    assert result.processed_habit_ids == [active.id]
    assert result.failed_habit_ids == []


def test_batch_supports_cursor_pagination(
    db_session: Session,
) -> None:
    habits = [
        create_habit(
            db_session,
            title=f"Habit {index}",
            start_date=date(2026, 6, 23),
        )
        for index in range(1, 4)
    ]

    service = HabitMaintenanceService(db=db_session)
    first = service.process_active_habits(
        execution_time=execution_time(2026, 6, 23),
        limit=2,
    )

    assert first.processed_habit_ids == [
        habits[0].id,
        habits[1].id,
    ]
    assert first.next_cursor == habits[1].id

    second = service.process_active_habits(
        execution_time=execution_time(2026, 6, 23),
        after_habit_id=first.next_cursor,
        limit=2,
    )

    assert second.processed_habit_ids == [habits[2].id]
    assert second.next_cursor is None


def test_batch_can_filter_by_user(db_session: Session) -> None:
    second_user = User(
        id=2,
        email="second@memora.local",
        display_name="Second User",
        role="user",
    )
    db_session.add(second_user)
    db_session.commit()

    first_user_habit = create_habit(
        db_session,
        title="First user habit",
        start_date=date(2026, 6, 23),
    )
    second_user_habit = create_habit(
        db_session,
        user_id=2,
        title="Second user habit",
        start_date=date(2026, 6, 23),
    )

    service = HabitMaintenanceService(db=db_session)
    result = service.process_active_habits(
        execution_time=execution_time(2026, 6, 23),
        user_id=2,
    )

    assert result.processed_habit_ids == [
        second_user_habit.id
    ]
    assert first_user_habit.id not in result.processed_habit_ids


def test_batch_isolates_habit_failures(
    db_session: Session,
) -> None:
    valid_habit = create_habit(
        db_session,
        title="Valid habit",
        start_date=date(2026, 6, 23),
    )
    invalid_habit = create_habit(
        db_session,
        title="Invalid timezone habit",
        start_date=date(2026, 6, 23),
        timezone="Invalid/Timezone",
    )

    service = HabitMaintenanceService(db=db_session)
    result = service.process_active_habits(
        execution_time=execution_time(2026, 6, 23),
    )

    assert valid_habit.id in result.processed_habit_ids
    assert invalid_habit.id in result.failed_habit_ids


def test_process_missing_habit_raises_error(
    db_session: Session,
) -> None:
    service = HabitMaintenanceService(db=db_session)

    with pytest.raises(HabitMaintenanceHabitNotFoundError):
        service.process_habit(
            habit_id=999,
            execution_time=execution_time(2026, 6, 23),
            user_id=1,
        )
        
def test_maintenance_schedules_habit_notifications(
    db_session: Session,
) -> None:
    from backend.app.db.models import Notification

    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 23),
        reminder_times=["07:00:00"],
    )
    service = HabitMaintenanceService(db=db_session)

    result = service.process_habit(
        habit_id=habit.id,
        execution_time=execution_time(2026, 6, 23),
        user_id=1,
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

    assert result.created_notification_count == 1
    assert len(notifications) == 1
    assert notifications[0].notification_type == "habit"


def test_notification_failure_does_not_undo_maintenance(
    db_session: Session,
) -> None:
    class CrashingHabitNotificationService:
        def schedule_habit_notifications(self, **kwargs):
            raise RuntimeError("notification scheduling failed")

    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 23),
    )
    service = HabitMaintenanceService(
        db=db_session,
        notification_service=(
            CrashingHabitNotificationService()
        ),
    )

    result = service.process_habit(
        habit_id=habit.id,
        execution_time=execution_time(2026, 6, 23),
        user_id=1,
    )

    assert result.processed_habit_ids == [habit.id]
    assert result.refreshed_habit_ids == [habit.id]
    assert result.notification_failed_habit_ids == [
        habit.id
    ]