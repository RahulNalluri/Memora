from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Habit, HabitCompletion, User
from backend.app.services.habit_dashboard import (
    HabitDashboardCalculationError,
    HabitDashboardService,
    InvalidHabitDashboardGeneratedAtError,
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


def generated_at(
    year: int,
    month: int,
    day: int,
) -> datetime:
    return datetime(
        year,
        month,
        day,
        12,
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
        "start_date": date(2026, 6, 24),
        "timezone": "UTC",
        "reminder_times": [],
        "current_streak": 0,
        "longest_streak": 0,
        "total_completions": 0,
    }
    values.update(overrides)

    habit = Habit(**values)
    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    return habit


def create_completion(
    db_session: Session,
    *,
    habit: Habit,
    period_start: date,
    period_end: date,
    status: str = "pending",
    completion_count: int = 0,
    target_count: int | None = None,
) -> HabitCompletion:
    completed_at = None
    missed_at = None

    if status == "completed":
        completed_at = datetime.now(UTC).replace(tzinfo=None)

    if status == "missed":
        missed_at = datetime.now(UTC).replace(tzinfo=None)

    completion = HabitCompletion(
        habit_id=habit.id,
        user_id=habit.user_id,
        period_start=period_start,
        period_end=period_end,
        status=status,
        completion_count=completion_count,
        target_count_snapshot=target_count or habit.target_count,
        completed_at=completed_at,
        missed_at=missed_at,
    )

    db_session.add(completion)
    db_session.commit()
    db_session.refresh(completion)

    return completion


def completion_count(db_session: Session) -> int:
    return db_session.scalar(
        select(func.count(HabitCompletion.id))
    ) or 0


def test_empty_dashboard_returns_zero_summary(
    db_session: Session,
) -> None:
    service = HabitDashboardService(db=db_session)

    dashboard = service.get_dashboard(
        as_of_date=date(2026, 6, 24),
        generated_at=generated_at(2026, 6, 24),
        user_id=1,
    )

    assert dashboard.active_habits == 0
    assert dashboard.due_on_date == 0
    assert dashboard.items == []


def test_daily_habit_without_completion_is_pending_and_read_only(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        reminder_times=[
            "18:00:00",
            "07:00:00",
            "07:00:00",
        ],
    )
    service = HabitDashboardService(db=db_session)
    count_before = completion_count(db_session)

    dashboard = service.get_dashboard(
        as_of_date=date(2026, 6, 24),
        generated_at=generated_at(2026, 6, 24),
        user_id=1,
    )

    count_after = completion_count(db_session)
    item = dashboard.items[0]

    assert dashboard.active_habits == 1
    assert dashboard.pending_due == 1
    assert item.habit_id == habit.id
    assert item.completion_id is None
    assert item.status == "pending"
    assert item.reminder_times == [time(7, 0), time(18, 0)]
    assert count_after == count_before == 0


def test_dashboard_counts_existing_completion_statuses(
    db_session: Session,
) -> None:
    statuses = [
        ("Pending", "pending", 0),
        ("Missed", "missed", 0),
        ("Completed", "completed", 1),
        ("Skipped", "skipped", 0),
    ]
    habits: list[Habit] = []

    for index, (title, status, count) in enumerate(statuses):
        habit = create_habit(
            db_session,
            title=title,
            current_streak=index,
            longest_streak=index,
            total_completions=index,
        )
        habits.append(habit)
        create_completion(
            db_session,
            habit=habit,
            period_start=date(2026, 6, 24),
            period_end=date(2026, 6, 24),
            status=status,
            completion_count=count,
        )

    service = HabitDashboardService(db=db_session)
    dashboard = service.get_dashboard(
        as_of_date=date(2026, 6, 24),
        generated_at=generated_at(2026, 6, 24),
        user_id=1,
    )

    assert dashboard.active_habits == 4
    assert dashboard.due_on_date == 4
    assert dashboard.pending_due == 1
    assert dashboard.missed_due == 1
    assert dashboard.completed_due == 1
    assert dashboard.skipped_due == 1
    assert dashboard.best_current_streak == 3
    assert dashboard.total_completions == 6

    assert [item.status for item in dashboard.items] == [
        "pending",
        "missed",
        "completed",
        "skipped",
    ]


def test_fixed_weekly_habit_uses_configured_weekdays(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        frequency="weekly",
        schedule_mode="fixed",
        days_of_week=[0, 2],
        start_date=date(2026, 6, 22),
    )
    service = HabitDashboardService(db=db_session)

    tuesday = service.get_dashboard(
        as_of_date=date(2026, 6, 23),
        generated_at=generated_at(2026, 6, 23),
        user_id=1,
    )
    wednesday = service.get_dashboard(
        as_of_date=date(2026, 6, 24),
        generated_at=generated_at(2026, 6, 24),
        user_id=1,
    )

    assert tuesday.active_habits == 1
    assert tuesday.due_on_date == 0
    assert wednesday.due_on_date == 1


def test_fixed_monthly_habit_uses_configured_day(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=15,
        monthly_overflow_policy="last_day",
        start_date=date(2026, 6, 1),
    )
    service = HabitDashboardService(db=db_session)

    due = service.get_dashboard(
        as_of_date=date(2026, 6, 15),
        generated_at=generated_at(2026, 6, 15),
        user_id=1,
    )
    not_due = service.get_dashboard(
        as_of_date=date(2026, 6, 16),
        generated_at=generated_at(2026, 6, 16),
        user_id=1,
    )

    assert due.due_on_date == 1
    assert not_due.due_on_date == 0


def test_flexible_weekly_habit_is_due_on_period_end(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        frequency="weekly",
        schedule_mode="flexible",
        start_date=date(2026, 6, 22),
    )
    service = HabitDashboardService(db=db_session)

    before_end = service.get_dashboard(
        as_of_date=date(2026, 6, 27),
        generated_at=generated_at(2026, 6, 27),
        user_id=1,
    )
    period_end = service.get_dashboard(
        as_of_date=date(2026, 6, 28),
        generated_at=generated_at(2026, 6, 28),
        user_id=1,
    )

    assert before_end.due_on_date == 0
    assert period_end.due_on_date == 1


def test_flexible_monthly_habit_is_due_on_period_end(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="flexible",
        start_date=date(2026, 6, 1),
    )
    service = HabitDashboardService(db=db_session)

    before_end = service.get_dashboard(
        as_of_date=date(2026, 6, 29),
        generated_at=generated_at(2026, 6, 29),
        user_id=1,
    )
    period_end = service.get_dashboard(
        as_of_date=date(2026, 6, 30),
        generated_at=generated_at(2026, 6, 30),
        user_id=1,
    )

    assert before_end.due_on_date == 0
    assert period_end.due_on_date == 1


def test_monthly_skip_overflow_is_not_due(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="skip",
        start_date=date(2026, 2, 1),
    )
    service = HabitDashboardService(db=db_session)

    dashboard = service.get_dashboard(
        as_of_date=date(2026, 2, 28),
        generated_at=generated_at(2026, 2, 28),
        user_id=1,
    )

    assert dashboard.active_habits == 1
    assert dashboard.due_on_date == 0


def test_dashboard_excludes_inactive_lifecycle_and_statuses(
    db_session: Session,
) -> None:
    active = create_habit(
        db_session,
        title="Active",
        start_date=date(2026, 6, 24),
    )
    create_habit(
        db_session,
        title="Paused",
        status="paused",
        start_date=date(2026, 6, 24),
    )
    create_habit(
        db_session,
        title="Archived",
        status="archived",
        start_date=date(2026, 6, 24),
    )
    create_habit(
        db_session,
        title="Future",
        start_date=date(2026, 6, 25),
    )
    create_habit(
        db_session,
        title="Ended",
        start_date=date(2026, 6, 20),
        end_date=date(2026, 6, 23),
    )

    service = HabitDashboardService(db=db_session)
    dashboard = service.get_dashboard(
        as_of_date=date(2026, 6, 24),
        generated_at=generated_at(2026, 6, 24),
        user_id=1,
    )

    assert dashboard.active_habits == 1
    assert dashboard.due_on_date == 1
    assert dashboard.items[0].habit_id == active.id


def test_stale_pending_period_is_displayed_as_missed_without_update(
    db_session: Session,
) -> None:
    habit = create_habit(
        db_session,
        start_date=date(2026, 6, 23),
    )
    completion = create_completion(
        db_session,
        habit=habit,
        period_start=date(2026, 6, 23),
        period_end=date(2026, 6, 23),
        status="pending",
    )
    service = HabitDashboardService(db=db_session)

    dashboard = service.get_dashboard(
        as_of_date=date(2026, 6, 23),
        generated_at=generated_at(2026, 6, 24),
        user_id=1,
    )

    db_session.refresh(completion)

    assert dashboard.missed_due == 1
    assert dashboard.items[0].status == "missed"
    assert completion.status == "pending"


def test_dashboard_is_scoped_by_user(
    db_session: Session,
) -> None:
    second_user = User(
        id=2,
        email="second@memora.local",
        display_name="Second User",
        role="user",
    )
    db_session.add(second_user)
    db_session.commit()

    first = create_habit(
        db_session,
        title="First user habit",
    )
    second = create_habit(
        db_session,
        user_id=2,
        title="Second user habit",
    )

    service = HabitDashboardService(db=db_session)
    dashboard = service.get_dashboard(
        as_of_date=date(2026, 6, 24),
        generated_at=generated_at(2026, 6, 24),
        user_id=2,
    )

    assert dashboard.active_habits == 1
    assert dashboard.items[0].habit_id == second.id
    assert dashboard.items[0].habit_id != first.id


def test_dashboard_rejects_naive_generated_at(
    db_session: Session,
) -> None:
    service = HabitDashboardService(db=db_session)

    with pytest.raises(
        InvalidHabitDashboardGeneratedAtError,
        match="must be timezone-aware",
    ):
        service.get_dashboard(
            as_of_date=date(2026, 6, 24),
            generated_at=datetime(2026, 6, 24, 12, 0),
            user_id=1,
        )


def test_dashboard_rejects_invalid_habit_timezone(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        timezone="Invalid/Timezone",
    )
    service = HabitDashboardService(db=db_session)

    with pytest.raises(
        HabitDashboardCalculationError,
        match="Unknown habit timezone",
    ):
        service.get_dashboard(
            as_of_date=date(2026, 6, 24),
            generated_at=generated_at(2026, 6, 24),
            user_id=1,
        )


def test_dashboard_rejects_invalid_reminder_time(
    db_session: Session,
) -> None:
    create_habit(
        db_session,
        reminder_times=["not-a-time"],
    )
    service = HabitDashboardService(db=db_session)

    with pytest.raises(
        HabitDashboardCalculationError,
        match="Invalid habit reminder time",
    ):
        service.get_dashboard(
            as_of_date=date(2026, 6, 24),
            generated_at=generated_at(2026, 6, 24),
            user_id=1,
        )