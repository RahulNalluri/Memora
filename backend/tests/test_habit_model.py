from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Habit, HabitCompletion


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


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def create_habit(db_session: Session) -> Habit:
    habit = Habit(
        user_id=1,
        title="Exercise",
        description="Exercise three times every week.",
        frequency="weekly",
        schedule_mode="fixed",
        target_count=3,
        days_of_week=[0, 2, 4],
        start_date=date(2026, 6, 22),
        timezone="Asia/Kolkata",
        reminder_times=["07:00:00"],
    )

    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    return habit


def test_habit_tables_are_created() -> None:
    table_names = set(Base.metadata.tables.keys())

    assert "habits" in table_names
    assert "habit_completions" in table_names


def test_create_habit_with_defaults(db_session: Session) -> None:
    habit = Habit(
        user_id=1,
        title="Drink water",
        frequency="daily",
        schedule_mode="fixed",
        target_count=8,
        start_date=date(2026, 6, 22),
        timezone="Asia/Kolkata",
    )

    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    assert habit.id is not None
    assert habit.status == "active"
    assert habit.days_of_week == []
    assert habit.reminder_times == []
    assert habit.current_streak == 0
    assert habit.longest_streak == 0
    assert habit.total_completions == 0


def test_create_habit_completion(db_session: Session) -> None:
    habit = create_habit(db_session)

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 28),
        status="completed",
        completion_count=3,
        target_count_snapshot=3,
        completed_at=utc_now(),
    )

    db_session.add(completion)
    db_session.commit()
    db_session.refresh(completion)

    assert completion.id is not None
    assert completion.status == "completed"
    assert completion.completion_count == 3
    assert completion.habit.id == habit.id


def test_habit_rejects_invalid_day_of_month(db_session: Session) -> None:
    habit = Habit(
        user_id=1,
        title="Monthly review",
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=32,
        monthly_overflow_policy="last_day",
        start_date=date(2026, 6, 22),
    )

    db_session.add(habit)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_habit_rejects_invalid_monthly_overflow_policy(
    db_session: Session,
) -> None:
    habit = Habit(
        user_id=1,
        title="Monthly review",
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="invalid",
        start_date=date(2026, 6, 22),
    )

    db_session.add(habit)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_habit_rejects_invalid_daily_schedule(db_session: Session) -> None:
    habit = Habit(
        user_id=1,
        title="Invalid daily habit",
        frequency="daily",
        schedule_mode="fixed",
        day_of_month=1,
        start_date=date(2026, 6, 22),
    )

    db_session.add(habit)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_habit_rejects_invalid_streak_order(db_session: Session) -> None:
    habit = Habit(
        user_id=1,
        title="Invalid streak",
        frequency="daily",
        schedule_mode="fixed",
        start_date=date(2026, 6, 22),
        current_streak=5,
        longest_streak=3,
    )

    db_session.add(habit)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_habit_completion_rejects_duplicate_period(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    first = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 28),
        target_count_snapshot=3,
    )
    second = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 28),
        target_count_snapshot=3,
    )

    db_session.add(first)
    db_session.commit()
    db_session.add(second)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_completed_record_requires_completed_at(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 28),
        status="completed",
        completion_count=3,
        target_count_snapshot=3,
    )

    db_session.add(completion)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_habit_completion_rejects_invalid_period(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 28),
        period_end=date(2026, 6, 22),
        target_count_snapshot=3,
    )

    db_session.add(completion)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_habit_delete_cascades_completion_records(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=1,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 28),
        target_count_snapshot=3,
    )

    habit.completions.append(completion)
    db_session.commit()

    completion_id = completion.id

    db_session.delete(habit)
    db_session.commit()

    saved_completion = db_session.scalar(
        select(HabitCompletion).where(
            HabitCompletion.id == completion_id
        )
    )

    assert saved_completion is None