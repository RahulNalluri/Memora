from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Habit, User
from backend.app.services.habit_completion import (
    HabitCompletionNotFoundError,
    HabitCompletionService,
    HabitNotActiveError,
    InvalidHabitCompletionAmountError,
    InvalidHabitCompletionStatusError,
    InvalidHabitCompletionTransitionError,
    InvalidHabitPeriodDateError,
    InvalidHabitPeriodRangeError,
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
        "start_date": date(2026, 6, 1),
        "timezone": "Asia/Kolkata",
        "reminder_times": [],
    }
    values.update(overrides)

    habit = Habit(**values)
    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    return habit


def test_create_daily_completion_period(db_session: Session) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)

    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
    )

    assert completion.period_start == date(2026, 6, 22)
    assert completion.period_end == date(2026, 6, 22)
    assert completion.status == "pending"
    assert completion.completion_count == 0
    assert completion.target_count_snapshot == 1


def test_create_weekly_completion_period(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        frequency="weekly",
        schedule_mode="fixed",
        target_count=3,
        days_of_week=[0, 2, 4],
    )
    service = HabitCompletionService(db=db_session)

    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 24),
    )

    assert completion.period_start == date(2026, 6, 22)
    assert completion.period_end == date(2026, 6, 28)
    assert completion.target_count_snapshot == 3


def test_create_monthly_completion_period(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=15,
        monthly_overflow_policy="last_day",
    )
    service = HabitCompletionService(db=db_session)

    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 15),
    )

    assert completion.period_start == date(2026, 6, 1)
    assert completion.period_end == date(2026, 6, 30)


def test_missing_period_date_uses_habit_timezone_today(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2020, 1, 1),
        timezone="Asia/Kolkata",
    )
    service = HabitCompletionService(db=db_session)

    completion = service.get_or_create_completion(habit_id=habit.id)

    expected_date = datetime.now(ZoneInfo("Asia/Kolkata")).date()

    assert completion.period_start == expected_date
    assert completion.period_end == expected_date


def test_get_or_create_returns_existing_period(db_session: Session) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)

    first = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
    )
    second = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
    )

    assert first.id == second.id


def test_initial_count_can_complete_period(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        target_count=3,
    )
    service = HabitCompletionService(db=db_session)

    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=3,
    )

    db_session.refresh(habit)

    assert completion.status == "completed"
    assert completion.completed_at is not None
    assert habit.total_completions == 1


def test_period_date_before_habit_start_is_rejected(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 10),
    )
    service = HabitCompletionService(db=db_session)

    with pytest.raises(
        InvalidHabitPeriodDateError,
        match="earlier than start_date",
    ):
        service.get_or_create_completion(
            habit_id=habit.id,
            period_date=date(2026, 6, 1),
        )


def test_paused_habit_cannot_create_new_completion(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        status="paused",
    )
    service = HabitCompletionService(db=db_session)

    with pytest.raises(HabitNotActiveError):
        service.get_or_create_completion(
            habit_id=habit.id,
            period_date=date(2026, 6, 22),
        )


def test_increment_completes_target(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        target_count=2,
    )
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
    )

    service.apply_action(
        completion_id=completion.id,
        action="increment",
    )
    updated = service.apply_action(
        completion_id=completion.id,
        action="increment",
    )

    db_session.refresh(habit)

    assert updated.completion_count == 2
    assert updated.status == "completed"
    assert updated.completed_at is not None
    assert habit.total_completions == 1


def test_decrement_rejects_amount_above_current_count(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        target_count=3,
    )
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=1,
    )

    with pytest.raises(
        InvalidHabitCompletionAmountError,
        match="cannot exceed current count",
    ):
        service.apply_action(
            completion_id=completion.id,
            action="decrement",
            amount=2,
        )


def test_decrement_reopens_completed_period(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        target_count=2,
    )
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=2,
    )

    updated = service.apply_action(
        completion_id=completion.id,
        action="decrement",
    )

    db_session.refresh(habit)

    assert updated.completion_count == 1
    assert updated.status == "pending"
    assert updated.completed_at is None
    assert habit.total_completions == 0


def test_complete_sets_count_to_target(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        target_count=5,
    )
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=2,
    )

    completed = service.apply_action(
        completion_id=completion.id,
        action="complete",
    )

    assert completed.status == "completed"
    assert completed.completion_count == 5
    assert completed.completed_at is not None


def test_mark_missed_preserves_partial_count(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        target_count=3,
    )
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=1,
    )

    missed = service.apply_action(
        completion_id=completion.id,
        action="mark_missed",
    )

    assert missed.status == "missed"
    assert missed.completion_count == 1
    assert missed.missed_at is not None
    assert missed.completed_at is None


def test_completed_period_cannot_be_marked_missed(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=1,
    )

    with pytest.raises(
        InvalidHabitCompletionTransitionError,
        match="cannot be marked missed",
    ):
        service.apply_action(
            completion_id=completion.id,
            action="mark_missed",
        )


def test_skip_clears_completion_and_missed_timestamps(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=1,
    )

    skipped = service.apply_action(
        completion_id=completion.id,
        action="skip",
    )

    db_session.refresh(habit)

    assert skipped.status == "skipped"
    assert skipped.completion_count == 1
    assert skipped.completed_at is None
    assert skipped.missed_at is None
    assert habit.total_completions == 0


def test_reset_preserves_existing_note(db_session: Session) -> None:
    habit = create_habit(
        db_session,
        target_count=3,
    )
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        initial_count=1,
        note="Felt tired",
    )

    service.apply_action(
        completion_id=completion.id,
        action="mark_missed",
    )
    reset = service.apply_action(
        completion_id=completion.id,
        action="reset",
    )

    assert reset.status == "pending"
    assert reset.completion_count == 0
    assert reset.completed_at is None
    assert reset.missed_at is None
    assert reset.note == "Felt tired"


def test_count_action_requires_reset_after_skip(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
    )

    service.apply_action(
        completion_id=completion.id,
        action="skip",
    )

    with pytest.raises(
        InvalidHabitCompletionTransitionError,
        match="Reset the habit period",
    ):
        service.apply_action(
            completion_id=completion.id,
            action="increment",
        )


def test_monthly_skip_overflow_creates_skipped_period(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="skip",
        start_date=date(2026, 1, 1),
    )
    service = HabitCompletionService(db=db_session)

    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 2, 15),
    )

    assert completion.period_start == date(2026, 2, 1)
    assert completion.period_end == date(2026, 2, 28)
    assert completion.status == "skipped"


def test_list_completions_filters_status_and_period(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)

    first = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 21),
    )
    service.apply_action(
        completion_id=first.id,
        action="complete",
    )

    service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
    )

    results = service.list_completions(
        habit_id=habit.id,
        status="COMPLETED",
        period_after=date(2026, 6, 1),
        period_before=date(2026, 6, 30),
    )

    assert [result.id for result in results] == [first.id]


def test_list_completions_rejects_invalid_status(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)

    with pytest.raises(InvalidHabitCompletionStatusError):
        service.list_completions(
            habit_id=habit.id,
            status="deleted",
        )


def test_list_completions_rejects_invalid_period_range(
    db_session: Session,
) -> None:
    habit = create_habit(db_session)
    service = HabitCompletionService(db=db_session)

    with pytest.raises(InvalidHabitPeriodRangeError):
        service.list_completions(
            habit_id=habit.id,
            period_after=date(2026, 6, 30),
            period_before=date(2026, 6, 1),
        )


def test_completion_is_scoped_by_user(db_session: Session) -> None:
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
    service = HabitCompletionService(db=db_session)
    completion = service.get_or_create_completion(
        habit_id=habit.id,
        period_date=date(2026, 6, 22),
        user_id=2,
    )

    assert service.get_completion(
        completion_id=completion.id,
        user_id=1,
    ) is None

    with pytest.raises(HabitCompletionNotFoundError):
        service.apply_action(
            completion_id=completion.id,
            action="complete",
            user_id=1,
        )