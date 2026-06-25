from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Birthday, Reminder, Task, WatchlistItem
from backend.app.services.birthday import BirthdayService
from backend.app.services.daily_briefing_context import (
    DailyBriefingContextService,
)


class FakeHabitDashboardItem:
    habit_id = 1
    completion_id = 10
    title = "Exercise"
    frequency = "daily"
    schedule_mode = "fixed"
    timezone = "Asia/Kolkata"
    period_start = date(2026, 6, 25)
    period_end = date(2026, 6, 25)
    status = "pending"
    completion_count = 0
    target_count = 1
    progress_percentage = 0.0
    current_streak = 5
    longest_streak = 10
    reminder_times = [time(7, 0)]


class FakeHabitDashboard:
    as_of_date = date(2026, 6, 25)
    generated_at = datetime(2026, 6, 25, 1, 0, tzinfo=UTC)
    active_habits = 1
    due_on_date = 1
    completed_due = 0
    pending_due = 1
    missed_due = 0
    skipped_due = 0
    best_current_streak = 5
    total_completions = 10
    items = [FakeHabitDashboardItem()]


class FakeHabitDashboardService:
    def get_dashboard(self, **kwargs):
        return FakeHabitDashboard()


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


def create_birthday(
    db_session: Session,
    **overrides,
) -> Birthday:
    values = {
        "name": "Rahul",
        "birth_month": 6,
        "birth_day": 25,
        "birth_year": 1990,
        "relationship": "Friend",
        "timezone": "Asia/Kolkata",
        "reminder_days_before": [7, 1, 0],
        "reminder_time": time(9, 0),
        "user_id": 1,
    }
    values.update(overrides)

    return BirthdayService(db=db_session).create_birthday(**values)


def test_context_includes_expected_sections(
    db_session: Session,
) -> None:
    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert [section.section_type for section in sections] == [
        "emails",
        "birthdays",
        "habits",
        "tasks",
        "reminders",
        "watchlist",
    ]


def test_context_includes_upcoming_birthdays(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    birthday_section = sections[1]

    assert birthday_section.section_type == "birthdays"
    assert birthday_section.items[0].source_id == birthday.id
    assert birthday_section.items[0].title == "Rahul"
    assert birthday_section.items[0].priority == "high"


def test_context_includes_habit_dashboard_items(
    db_session: Session,
) -> None:
    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    habit_section = sections[2]

    assert habit_section.section_type == "habits"
    assert habit_section.items[0].title == "Exercise"
    assert habit_section.items[0].metadata["current_streak"] == 5
    assert habit_section.items[0].metadata["status"] == "pending"


def test_context_includes_pending_tasks(
    db_session: Session,
) -> None:
    task = Task(
        user_id=1,
        title="Finish report",
        description="Submit the weekly report",
        status="pending",
        priority="high",
        due_date=datetime(2026, 6, 25, 18, 0),
        category="work",
    )
    db_session.add(task)
    db_session.commit()

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    task_section = sections[3]

    assert task_section.section_type == "tasks"
    assert task_section.items[0].source_id == task.id
    assert task_section.items[0].priority == "high"
    assert task_section.items[0].metadata["due_today"] is True


def test_context_excludes_completed_and_archived_tasks(
    db_session: Session,
) -> None:
    db_session.add_all(
        [
            Task(
                user_id=1,
                title="Done",
                status="completed",
                priority="medium",
            ),
            Task(
                user_id=1,
                title="Archived",
                status="archived",
                priority="medium",
            ),
        ]
    )
    db_session.commit()

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert sections[3].items == []


def test_context_includes_due_reminders(
    db_session: Session,
) -> None:
    reminder = Reminder(
        user_id=1,
        title="Pay bill",
        note="Electricity bill",
        status="pending",
        priority="urgent",
        due_at=datetime(2026, 6, 25, 9, 0),
    )
    db_session.add(reminder)
    db_session.commit()

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    reminder_section = sections[4]

    assert reminder_section.section_type == "reminders"
    assert reminder_section.items[0].source_id == reminder.id
    assert reminder_section.items[0].priority == "urgent"


def test_context_includes_pending_watchlist_items(
    db_session: Session,
) -> None:
    item = WatchlistItem(
        user_id=1,
        title="Fight Club",
        item_type="movie",
        status="pending",
        planned_for=datetime(2026, 6, 28, 20, 0),
    )
    db_session.add(item)
    db_session.commit()

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    watchlist_section = sections[5]

    assert watchlist_section.section_type == "watchlist"
    assert watchlist_section.items[0].source_id == item.id
    assert watchlist_section.items[0].title == "Fight Club"
    assert watchlist_section.items[0].metadata["item_type"] == "movie"


def test_source_counts_counts_items_per_section(
    db_session: Session,
) -> None:
    db_session.add(
        Task(
            user_id=1,
            title="Finish report",
            status="pending",
            priority="high",
        )
    )
    db_session.commit()

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert service.source_counts(sections) == {
        "emails": 0,
        "birthdays": 0,
        "habits": 1,
        "tasks": 1,
        "reminders": 0,
        "watchlist": 0,
    }