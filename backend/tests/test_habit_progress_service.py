from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Habit, HabitCompletion, User
from backend.app.services.habit_progress import (
    HabitProgressHabitNotFoundError,
    HabitProgressService,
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


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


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
        "start_date": date(2026, 6, 20),
        "timezone": "Asia/Kolkata",
        "reminder_times": [],
    }
    values.update(overrides)

    habit = Habit(**values)
    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    return habit


def add_completion(
    db_session: Session,
    *,
    habit: Habit,
    period_start: date,
    period_end: date,
    status: str,
    completion_count: int | None = None,
    target_count: int | None = None,
) -> HabitCompletion:
    resolved_target = target_count or habit.target_count

    if completion_count is None:
        completion_count = (
            resolved_target
            if status == "completed"
            else 0
        )

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=habit.user_id,
        period_start=period_start,
        period_end=period_end,
        status=status,
        completion_count=completion_count,
        target_count_snapshot=resolved_target,
        completed_at=(
            utc_now()
            if status == "completed"
            else None
        ),
        missed_at=(
            utc_now()
            if status == "missed"
            else None
        ),
    )

    db_session.add(completion)
    db_session.commit()
    db_session.refresh(completion)

    return completion


def test_not_started_habit_has_empty_progress(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2026, 7, 1),
    )
    service = HabitProgressService(db=db_session)

    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.lifecycle_state == "not_started"
    assert progress.period_start is None
    assert progress.period_status is None
    assert progress.current_streak == 0
    assert progress.longest_streak == 0
    assert progress.total_tracked_periods == 0


def test_current_pending_period_does_not_break_streak(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 20),
        period_end=date(2026, 6, 20),
        status="completed",
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 21),
        period_end=date(2026, 6, 21),
        status="completed",
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.period_status == "pending"
    assert progress.current_streak == 2
    assert progress.longest_streak == 2
    assert progress.total_completed_periods == 2
    assert progress.total_tracked_periods == 2


def test_current_completed_period_updates_streak_immediately(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    for day in (20, 21, 22):
        add_completion(
            db_session,
            habit=habit,
            period_start=date(2026, 6, day),
            period_end=date(2026, 6, day),
            status="completed",
        )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.period_status == "completed"
    assert progress.current_streak == 3
    assert progress.longest_streak == 3


def test_missed_period_resets_current_streak(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    for day in (20, 21):
        add_completion(
            db_session,
            habit=habit,
            period_start=date(2026, 6, day),
            period_end=date(2026, 6, day),
            status="completed",
        )

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 22),
        status="missed",
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 23),
        period_end=date(2026, 6, 23),
        status="completed",
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 23),
    )

    assert progress.current_streak == 1
    assert progress.longest_streak == 2
    assert progress.total_missed_periods == 1


def test_skipped_period_is_neutral_for_streak(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 20),
        period_end=date(2026, 6, 20),
        status="completed",
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 21),
        period_end=date(2026, 6, 21),
        status="skipped",
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 22),
        status="completed",
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.current_streak == 2
    assert progress.longest_streak == 2
    assert progress.total_completed_periods == 2
    assert progress.total_skipped_periods == 1


def test_past_pending_period_is_treated_as_missed(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 20),
        period_end=date(2026, 6, 20),
        status="pending",
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 21),
    )

    assert progress.current_streak == 0
    assert progress.total_missed_periods == 1
    assert progress.period_status == "pending"


def test_missing_historical_period_is_treated_as_missed(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 20),
        period_end=date(2026, 6, 20),
        status="completed",
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 22),
        status="completed",
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.current_streak == 1
    assert progress.longest_streak == 1
    assert progress.total_missed_periods == 1


def test_progress_percentage_is_calculated_and_capped(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        target_count=3,
        start_date=date(2026, 6, 22),
    )

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 22),
        status="pending",
        completion_count=2,
        target_count=3,
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.completion_count == 2
    assert progress.target_count == 3
    assert progress.progress_percentage == 66.67


def test_completed_progress_is_capped_at_one_hundred(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        target_count=3,
        start_date=date(2026, 6, 22),
    )

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 22),
        period_end=date(2026, 6, 22),
        status="completed",
        completion_count=5,
        target_count=3,
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.progress_percentage == 100


def test_weekly_progress_uses_week_periods(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="weekly",
        schedule_mode="flexible",
        target_count=3,
        start_date=date(2026, 6, 1),
    )

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 1),
        period_end=date(2026, 6, 7),
        status="completed",
        completion_count=3,
        target_count=3,
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 8),
        period_end=date(2026, 6, 14),
        status="completed",
        completion_count=3,
        target_count=3,
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 15),
    )

    assert progress.period_start == date(2026, 6, 15)
    assert progress.period_end == date(2026, 6, 21)
    assert progress.period_status == "pending"
    assert progress.current_streak == 2
    assert progress.longest_streak == 2


def test_monthly_skip_overflow_is_neutral(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        target_count=1,
        day_of_month=31,
        monthly_overflow_policy="skip",
        start_date=date(2026, 1, 1),
    )

    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        status="completed",
    )
    add_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 3, 1),
        period_end=date(2026, 3, 31),
        status="completed",
    )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 3, 31),
    )

    assert progress.current_streak == 2
    assert progress.longest_streak == 2
    assert progress.total_completed_periods == 2
    assert progress.total_skipped_periods == 1
    assert progress.total_missed_periods == 0


def test_ended_habit_has_no_current_period(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 20),
        end_date=date(2026, 6, 21),
    )

    for day in (20, 21):
        add_completion(
            db_session,
            habit=habit,
            period_start=date(2026, 6, day),
            period_end=date(2026, 6, day),
            status="completed",
        )

    service = HabitProgressService(db=db_session)
    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.lifecycle_state == "ended"
    assert progress.period_start is None
    assert progress.period_status is None
    assert progress.current_streak == 2
    assert progress.longest_streak == 2


def test_archived_status_is_separate_from_lifecycle(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        status="archived",
        start_date=date(2026, 6, 22),
    )
    service = HabitProgressService(db=db_session)

    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    assert progress.habit_status == "archived"
    assert progress.lifecycle_state == "active"
    assert progress.period_status == "pending"


def test_refresh_cached_progress_updates_habit(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)

    for day in (20, 21):
        add_completion(
            db_session,
            habit=habit,
            period_start=date(2026, 6, day),
            period_end=date(2026, 6, day),
            status="completed",
        )

    service = HabitProgressService(db=db_session)
    progress = service.refresh_cached_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
    )

    db_session.refresh(habit)

    assert progress.current_streak == 2
    assert habit.current_streak == 2
    assert habit.longest_streak == 2
    assert habit.total_completions == 2


def test_progress_is_scoped_by_user(db_session: Session) -> None:
    second_user = User(
        id=2,
        email="second@memora.local",
        display_name="Second User",
        role="user",
    )
    db_session.add(second_user)
    db_session.commit()

    habit = create_habit(
        db_session,
        user_id=2,
        title="Second user habit",
    )
    service = HabitProgressService(db=db_session)

    with pytest.raises(HabitProgressHabitNotFoundError):
        service.calculate_progress(
            habit_id=habit.id,
            as_of_date=date(2026, 6, 22),
            user_id=1,
        )

    progress = service.calculate_progress(
        habit_id=habit.id,
        as_of_date=date(2026, 6, 22),
        user_id=2,
    )

    assert progress.user_id == 2