from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.app.core.datetime import INDIA_TIMEZONE, to_utc
from backend.app.schemas.reminder import (
    ReminderCreateRequest,
    ReminderListQuery,
    ReminderRead,
    ReminderUpdateRequest,
)


def future_datetime() -> datetime:
    return datetime.now() + timedelta(days=1)


def test_reminder_update_request_normalizes_action() -> None:
    request = ReminderUpdateRequest(action=" COMPLETE ")

    assert request.action == "complete"


def test_reminder_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        ReminderUpdateRequest(action="delete")


def test_reminder_create_request_accepts_valid_data() -> None:
    due_at = future_datetime()

    request = ReminderCreateRequest(
        title=" Watch Fight Club ",
        note=" Weekend watch reminder ",
        due_at=due_at,
        priority=" HIGH ",
        source_message_id=10,
        source_memory_id=20,
        reminder_metadata={"original_text": "this weekend"},
    )

    assert request.title == "Watch Fight Club"
    assert request.note == "Weekend watch reminder"
    assert request.due_at == to_utc(
        due_at,
        naive_timezone=INDIA_TIMEZONE,
    )
    assert request.priority == "high"
    assert request.source_message_id == 10
    assert request.source_memory_id == 20
    assert request.reminder_metadata == {"original_text": "this weekend"}


def test_reminder_create_request_defaults_priority_to_medium() -> None:
    request = ReminderCreateRequest(
        title="Watch Fight Club",
        due_at=future_datetime(),
    )

    assert request.priority == "medium"


def test_reminder_create_request_rejects_empty_title() -> None:
    with pytest.raises(ValidationError):
        ReminderCreateRequest(
            title="   ",
            due_at=future_datetime(),
        )


def test_reminder_create_request_rejects_invalid_priority() -> None:
    with pytest.raises(ValidationError):
        ReminderCreateRequest(
            title="Watch Fight Club",
            due_at=future_datetime(),
            priority="critical",
        )


def test_reminder_create_request_rejects_past_due_at() -> None:
    with pytest.raises(ValidationError):
        ReminderCreateRequest(
            title="Old reminder",
            due_at=datetime(2020, 1, 1, 10, 0, 0),
        )


def test_reminder_create_request_converts_empty_note_to_none() -> None:
    request = ReminderCreateRequest(
        title="Watch Fight Club",
        note="   ",
        due_at=future_datetime(),
    )

    assert request.note is None


def test_reminder_list_query_defaults_and_filters() -> None:
    due_after = datetime(2026, 6, 15, 0, 0, 0)
    due_before = datetime(2026, 6, 20, 23, 59, 0)

    query = ReminderListQuery(
        status=" PENDING ",
        priority=" HIGH ",
        due_after=due_after,
        due_before=due_before,
        limit=25,
    )

    assert query.status == "pending"
    assert query.priority == "high"
    assert query.due_after == due_after
    assert query.due_before == due_before
    assert query.limit == 25


def test_reminder_list_query_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        ReminderListQuery(status="missed")


def test_reminder_list_query_rejects_invalid_priority() -> None:
    with pytest.raises(ValidationError):
        ReminderListQuery(priority="critical")


def test_reminder_list_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        ReminderListQuery(limit=101)


def test_reminder_read_accepts_reminder_data() -> None:
    created_at = datetime(2026, 6, 15, 10, 0, 0)
    updated_at = datetime(2026, 6, 15, 10, 5, 0)
    due_at = datetime(2026, 6, 16, 18, 30, 0)

    reminder = ReminderRead(
        id=1,
        user_id=1,
        title=" Watch Fight Club ",
        note=" Weekend watch reminder ",
        status="pending",
        priority="medium",
        due_at=due_at,
        source_message_id=10,
        source_memory_id=20,
        created_at=created_at,
        updated_at=updated_at,
        completed_at=None,
        archived_at=None,
        reminder_metadata={"original_text": "this weekend"},
    )

    assert reminder.id == 1
    assert reminder.title == "Watch Fight Club"
    assert reminder.note == "Weekend watch reminder"
    assert reminder.status == "pending"
    assert reminder.priority == "medium"
    assert reminder.due_at == datetime(
        2026, 6, 17, 0, 0, tzinfo=INDIA_TIMEZONE
    )
    assert reminder.reminder_metadata == {"original_text": "this weekend"}

    serialized = reminder.model_dump(mode="json")
    assert serialized["due_at"].endswith("+05:30")


def test_reminder_read_rejects_empty_title() -> None:
    with pytest.raises(ValidationError):
        ReminderRead(
            id=1,
            user_id=1,
            title="   ",
            status="pending",
            priority="medium",
            due_at=datetime(2026, 6, 16, 18, 30, 0),
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )


def test_reminder_read_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        ReminderRead(
            id=1,
            user_id=1,
            title="Watch Fight Club",
            status="missed",
            priority="medium",
            due_at=datetime(2026, 6, 16, 18, 30, 0),
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )


def test_reminder_read_rejects_invalid_priority() -> None:
    with pytest.raises(ValidationError):
        ReminderRead(
            id=1,
            user_id=1,
            title="Watch Fight Club",
            status="pending",
            priority="critical",
            due_at=datetime(2026, 6, 16, 18, 30, 0),
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )


def test_reminder_read_converts_empty_note_to_none() -> None:
    reminder = ReminderRead(
        id=1,
        user_id=1,
        title="Watch Fight Club",
        note="   ",
        status="pending",
        priority="medium",
        due_at=datetime(2026, 6, 16, 18, 30, 0),
        created_at=datetime(2026, 6, 15, 10, 0, 0),
        updated_at=datetime(2026, 6, 15, 10, 5, 0),
    )

    assert reminder.note is None
