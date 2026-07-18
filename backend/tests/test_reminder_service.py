from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.conversation import ConversationService
from backend.app.services.memory import MemoryService
from backend.app.services.reminder import (
    EmptyReminderTitleError,
    InvalidReminderDateRangeError,
    InvalidReminderDueAtError,
    InvalidReminderPriorityError,
    InvalidReminderStatusError,
    ReminderNotFoundError,
    ReminderService,
    ReminderSourceNotFoundError,
)


@pytest.fixture
def db_session():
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


def future_datetime(days: int = 1) -> datetime:
    return datetime.now() + timedelta(days=days)


def make_reminder_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Remind me to watch Fight Club this weekend.",
        summary="User wants a reminder to watch Fight Club this weekend.",
        intent="create_reminder",
        memory_type="reminder",
        importance_score=7,
        confidence_score=0.9,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "Fight Club",
            },
            {
                "text": "this weekend",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["reminder", "watch", "fight club"],
        metadata={
            "due_text": "this weekend",
            "priority_hint": "medium",
        },
    )


def create_source_message_and_memory(db_session):
    conversation_service = ConversationService(db=db_session)
    memory_service = MemoryService(db=db_session)

    conversation = conversation_service.create_conversation(title="Reminders")
    message = conversation_service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="Remind me to watch Fight Club this weekend.",
    )
    memory = memory_service.save_memory(
        extraction=make_reminder_extraction(),
        source_message_id=message.id,
    )

    return message, memory


def test_create_reminder(db_session) -> None:
    service = ReminderService(db=db_session)
    due_at = future_datetime()

    reminder = service.create_reminder(
        title="  Watch Fight Club  ",
        note="  Weekend movie reminder  ",
        due_at=due_at,
        priority="HIGH",
        reminder_metadata={"due_text": "this weekend"},
    )

    assert reminder.id is not None
    assert reminder.user_id == 1
    assert reminder.title == "Watch Fight Club"
    assert reminder.note == "Weekend movie reminder"
    assert reminder.status == "pending"
    assert reminder.priority == "high"
    assert reminder.due_at == (
        due_at
        .replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        .astimezone(UTC)
        .replace(tzinfo=None)
    )
    assert reminder.completed_at is None
    assert reminder.archived_at is None
    assert reminder.reminder_metadata == {"due_text": "this weekend"}


def test_create_reminder_stores_aware_datetime_as_utc_naive(db_session) -> None:
    service = ReminderService(db=db_session)
    india_timezone = timezone(timedelta(hours=5, minutes=30))
    due_at = datetime.now(india_timezone) + timedelta(days=1)
    due_at = due_at.replace(hour=23, minute=0, second=0, microsecond=0)

    reminder = service.create_reminder(
        title="Watch FIFA finals",
        due_at=due_at,
    )

    expected = due_at.astimezone(UTC).replace(tzinfo=None)
    assert reminder.due_at == expected


def test_create_reminder_can_link_to_source_message_and_memory(db_session) -> None:
    message, memory = create_source_message_and_memory(db_session)
    service = ReminderService(db=db_session)

    reminder = service.create_reminder(
        title="Watch Fight Club",
        due_at=future_datetime(),
        source_message_id=message.id,
        source_memory_id=memory.id,
    )

    assert reminder.source_message_id == message.id
    assert reminder.source_memory_id == memory.id


def test_create_reminder_rejects_empty_title(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(EmptyReminderTitleError, match="Reminder title cannot be empty"):
        service.create_reminder(
            title="   ",
            due_at=future_datetime(),
        )


def test_create_reminder_rejects_invalid_priority(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(InvalidReminderPriorityError, match="Invalid reminder priority"):
        service.create_reminder(
            title="Watch Fight Club",
            due_at=future_datetime(),
            priority="critical",
        )


def test_create_reminder_rejects_past_due_at(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(
        InvalidReminderDueAtError,
        match="Reminder due_at must be in the future",
    ):
        service.create_reminder(
            title="Old reminder",
            due_at=datetime(2020, 1, 1, 10, 0, 0),
        )


def test_create_reminder_rejects_missing_source_message(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(ReminderSourceNotFoundError, match="Source message not found"):
        service.create_reminder(
            title="Watch Fight Club",
            due_at=future_datetime(),
            source_message_id=999,
        )


def test_create_reminder_rejects_missing_source_memory(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(ReminderSourceNotFoundError, match="Source memory not found"):
        service.create_reminder(
            title="Watch Fight Club",
            due_at=future_datetime(),
            source_memory_id=999,
        )


def test_list_reminders_excludes_archived_by_default(db_session) -> None:
    service = ReminderService(db=db_session)

    active_reminder = service.create_reminder(
        title="Active reminder",
        due_at=future_datetime(days=1),
    )
    archived_reminder = service.create_reminder(
        title="Archived reminder",
        due_at=future_datetime(days=2),
    )
    service.archive_reminder(reminder_id=archived_reminder.id)

    reminders = service.list_reminders()

    assert [reminder.id for reminder in reminders] == [active_reminder.id]


def test_list_reminders_can_include_archived(db_session) -> None:
    service = ReminderService(db=db_session)

    active_reminder = service.create_reminder(
        title="Active reminder",
        due_at=future_datetime(days=1),
    )
    archived_reminder = service.create_reminder(
        title="Archived reminder",
        due_at=future_datetime(days=2),
    )
    service.archive_reminder(reminder_id=archived_reminder.id)

    reminders = service.list_reminders(include_archived=True)

    assert {reminder.id for reminder in reminders} == {
        active_reminder.id,
        archived_reminder.id,
    }


def test_list_reminders_can_filter_by_status(db_session) -> None:
    service = ReminderService(db=db_session)

    pending_reminder = service.create_reminder(
        title="Pending reminder",
        due_at=future_datetime(days=1),
    )
    completed_reminder = service.create_reminder(
        title="Completed reminder",
        due_at=future_datetime(days=2),
    )
    service.mark_completed(reminder_id=completed_reminder.id)

    reminders = service.list_reminders(status="COMPLETED")

    assert [reminder.id for reminder in reminders] == [completed_reminder.id]
    assert pending_reminder.id not in [reminder.id for reminder in reminders]


def test_list_reminders_can_filter_by_priority(db_session) -> None:
    service = ReminderService(db=db_session)

    high_reminder = service.create_reminder(
        title="High reminder",
        due_at=future_datetime(days=1),
        priority="high",
    )
    low_reminder = service.create_reminder(
        title="Low reminder",
        due_at=future_datetime(days=2),
        priority="low",
    )

    reminders = service.list_reminders(priority="HIGH")

    assert [reminder.id for reminder in reminders] == [high_reminder.id]
    assert low_reminder.id not in [reminder.id for reminder in reminders]


def test_list_reminders_can_filter_by_due_range(db_session) -> None:
    service = ReminderService(db=db_session)

    soon_reminder = service.create_reminder(
        title="Soon reminder",
        due_at=future_datetime(days=1),
    )
    later_reminder = service.create_reminder(
        title="Later reminder",
        due_at=future_datetime(days=5),
    )

    reminders = service.list_reminders(
        due_after=datetime.now(),
        due_before=datetime.now() + timedelta(days=2),
    )

    assert [reminder.id for reminder in reminders] == [soon_reminder.id]
    assert later_reminder.id not in [reminder.id for reminder in reminders]


def test_list_reminders_rejects_invalid_due_range(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(
        InvalidReminderDateRangeError,
        match="Reminder due_after cannot be later than due_before",
    ):
        service.list_reminders(
            due_after=datetime.now() + timedelta(days=5),
            due_before=datetime.now() + timedelta(days=1),
        )


def test_list_reminders_rejects_invalid_status(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(InvalidReminderStatusError, match="Invalid reminder status"):
        service.list_reminders(status="bad_status")


def test_list_reminders_respects_limit(db_session) -> None:
    service = ReminderService(db=db_session)

    first_reminder = service.create_reminder(
        title="First reminder",
        due_at=future_datetime(days=1),
    )
    second_reminder = service.create_reminder(
        title="Second reminder",
        due_at=future_datetime(days=2),
    )

    reminders = service.list_reminders(limit=1)

    assert [reminder.id for reminder in reminders] == [first_reminder.id]
    assert second_reminder.id not in [reminder.id for reminder in reminders]


def test_mark_completed(db_session) -> None:
    service = ReminderService(db=db_session)
    reminder = service.create_reminder(
        title="Watch Fight Club",
        due_at=future_datetime(),
    )

    completed = service.mark_completed(reminder_id=reminder.id)

    assert completed.status == "completed"
    assert completed.completed_at is not None
    assert completed.archived_at is None


def test_mark_pending_clears_completed_and_archived_timestamps(db_session) -> None:
    service = ReminderService(db=db_session)
    reminder = service.create_reminder(
        title="Watch Fight Club",
        due_at=future_datetime(),
    )

    service.mark_completed(reminder_id=reminder.id)
    service.archive_reminder(reminder_id=reminder.id)

    pending = service.mark_pending(reminder_id=reminder.id)

    assert pending.status == "pending"
    assert pending.completed_at is None
    assert pending.archived_at is None


def test_archive_reminder(db_session) -> None:
    service = ReminderService(db=db_session)
    reminder = service.create_reminder(
        title="Watch Fight Club",
        due_at=future_datetime(),
    )

    archived = service.archive_reminder(reminder_id=reminder.id)

    assert archived.status == "archived"
    assert archived.archived_at is not None


def test_mark_completed_rejects_missing_reminder(db_session) -> None:
    service = ReminderService(db=db_session)

    with pytest.raises(ReminderNotFoundError, match="Reminder not found"):
        service.mark_completed(reminder_id=999)
