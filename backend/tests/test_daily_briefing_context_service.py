from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import (
    Birthday,
    EmailAccount,
    EmailMessage,
    Reminder,
    Task,
    WatchlistItem,
)
from backend.app.services.birthday import BirthdayService
from backend.app.services.daily_briefing_context import (
    DailyBriefingContextService,
)
from backend.app.services.opportunity_preference import (
    OpportunityPreferenceService,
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


class FakeCompletedHabitDashboardItem(FakeHabitDashboardItem):
    status = "completed"
    completion_count = 1
    progress_percentage = 100.0
    current_streak = 6


class FakeCompletedHabitDashboard(FakeHabitDashboard):
    completed_due = 1
    pending_due = 0
    best_current_streak = 6
    items = [FakeCompletedHabitDashboardItem()]


class FakeCompletedHabitDashboardService:
    def get_dashboard(self, **kwargs):
        return FakeCompletedHabitDashboard()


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
        "tasks",
        "habits",
        "reminders",
        "birthdays",
        "watchlist",
    ]
    assert sections[0].summary == "No new opportunities today."


def test_context_includes_important_emails(
    db_session: Session,
) -> None:
    account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="rahul@example.com",
        display_name="Rahul",
    )
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)

    important_email = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="msg-important",
        thread_id="thread-1",
        subject="Internship confirmation needed",
        sender_name="Careers Team",
        sender_email="careers@example.com",
        received_at=datetime(2026, 6, 25, 9, 30),
        category="important",
        category_confidence=0.95,
        status="unread",
        importance_score=9,
        importance_reason="Sender asks for confirmation today.",
        is_action_required=True,
        action_due_at=datetime(2026, 6, 25, 18, 0),
        summary="Reply is needed for internship confirmation.",
        snippet="Please confirm your availability.",
        email_url="https://mail.google.com/mail/u/0/#inbox/msg-important",
        has_attachments=True,
        attachment_count=1,
        provider_labels=["INBOX", "IMPORTANT"],
    )
    spam_email = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="msg-spam",
        subject="Promotion",
        sender_email="promo@example.com",
        received_at=datetime(2026, 6, 25, 10, 0),
        category="spam",
        status="unread",
        importance_score=10,
    )
    db_session.add_all([important_email, spam_email])
    db_session.commit()
    db_session.refresh(important_email)
    OpportunityPreferenceService(db_session).upsert_preference(
        interests=["internships"],
        user_id=1,
    )

    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    email_section = sections[0]

    assert email_section.section_type == "emails"
    assert email_section.summary == "1 important email."
    assert len(email_section.items) == 1
    assert email_section.items[0].source_id == important_email.id
    assert email_section.items[0].title == "Internship confirmation needed"
    assert email_section.items[0].summary == (
        "Reply is needed for internship confirmation."
    )
    assert email_section.items[0].priority == "urgent"
    assert email_section.items[0].url == (
        "https://mail.google.com/mail/u/0/#inbox/msg-important"
    )
    assert email_section.items[0].metadata["sender_email"] == (
        "careers@example.com"
    )
    assert email_section.items[0].metadata["sender_name"] == "Careers Team"
    assert email_section.items[0].metadata["received_at"] == (
        "2026-06-25T09:30:00"
    )
    assert email_section.items[0].metadata["is_action_required"] is True
    assert email_section.items[0].metadata["provider_labels"] == [
        "INBOX",
        "IMPORTANT",
    ]
    assert email_section.items[0].metadata["briefing_kind"] == (
        "opportunity"
    )
    assert email_section.items[0].metadata["selection_reason"] == (
        "Matches your internships preference."
    )
    assert email_section.items[0].metadata["matched_interests"] == [
        "internships"
    ]


def test_context_uses_only_selected_email_accounts(
    db_session: Session,
) -> None:
    selected_account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="selected@example.com",
        status="active",
    )
    other_account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="other@example.com",
        status="active",
    )
    db_session.add_all([selected_account, other_account])
    db_session.commit()

    selected_email = EmailMessage(
        user_id=1,
        email_account_id=selected_account.id,
        external_message_id="selected-message",
        subject="Selected internship opportunity",
        sender_email="careers@example.com",
        received_at=datetime(2026, 6, 25, 9, 0),
        category="important",
        status="unread",
        importance_score=9,
        email_url="https://mail.google.com/mail/u/0/#inbox/selected-message",
    )
    other_email = EmailMessage(
        user_id=1,
        email_account_id=other_account.id,
        external_message_id="other-message",
        subject="Other account message",
        sender_email="other@example.com",
        received_at=datetime(2026, 6, 25, 10, 0),
        category="important",
        status="unread",
        importance_score=10,
    )
    db_session.add_all([selected_email, other_email])
    db_session.commit()

    sections = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    ).build_context(
        briefing_date=date(2026, 6, 25),
        email_account_ids=[selected_account.id],
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert [item.source_id for item in sections[0].items] == [
        selected_email.id
    ]


def test_context_includes_unread_opportunity_from_recent_days(
    db_session: Session,
) -> None:
    account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="opportunities@example.com",
        status="active",
    )
    db_session.add(account)
    db_session.commit()
    email = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="recent-opportunity",
        subject="Scholarship application deadline",
        sender_email="admissions@example.com",
        received_at=datetime(2026, 6, 22, 9, 0),
        category="work",
        status="unread",
        importance_score=2,
        email_url="https://mail.google.com/mail/u/0/#inbox/recent-opportunity",
    )
    db_session.add(email)
    db_session.commit()

    sections = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeHabitDashboardService(),
    ).build_context(
        briefing_date=date(2026, 6, 25),
        email_account_ids=[account.id],
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert [item.source_id for item in sections[0].items] == [email.id]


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
    birthday_section = sections[4]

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
    assert habit_section.items[0].summary == (
        "Still open today. Complete it to protect your 5-day streak."
    )


def test_context_appreciates_completed_habit_and_continued_streak(
    db_session: Session,
) -> None:
    service = DailyBriefingContextService(
        db=db_session,
        habit_dashboard_service=FakeCompletedHabitDashboardService(),
    )

    sections = service.build_context(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )
    habit_item = sections[2].items[0]

    assert habit_item.metadata["status"] == "completed"
    assert habit_item.summary == (
        "Nice work. Completed today, and your 6-day streak continues."
    )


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
    task_section = sections[1]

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

    assert sections[1].items == []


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
    reminder_section = sections[3]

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
