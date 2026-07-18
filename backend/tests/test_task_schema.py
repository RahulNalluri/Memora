from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from backend.app.core.datetime import INDIA_TIMEZONE
from backend.app.schemas.task import TaskRead, TaskUpdateRequest


def test_task_update_request_normalizes_action() -> None:
    request = TaskUpdateRequest(action=" COMPLETE ")

    assert request.action == "complete"


def test_task_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        TaskUpdateRequest(action="delete")


def test_task_read_accepts_task_data() -> None:
    created_at = datetime(2026, 6, 14, 10, 0, 0)
    updated_at = datetime(2026, 6, 14, 10, 5, 0)

    task = TaskRead(
        id=1,
        user_id=1,
        title="Submit assignment",
        description="Finish and submit assignment",
        status="pending",
        priority="high",
        due_date=None,
        category="college",
        source_message_id=10,
        source_memory_id=20,
        created_at=created_at,
        updated_at=updated_at,
        completed_at=None,
        archived_at=None,
        task_metadata={"due_text": "tomorrow"},
    )

    assert task.id == 1
    assert task.title == "Submit assignment"
    assert task.status == "pending"
    assert task.priority == "high"
    assert task.task_metadata == {"due_text": "tomorrow"}
    assert task.created_at == datetime(
        2026, 6, 14, 15, 30, tzinfo=INDIA_TIMEZONE
    )
    assert task.updated_at == datetime(
        2026, 6, 14, 15, 35, tzinfo=INDIA_TIMEZONE
    )


def test_task_read_converts_local_due_date_to_utc() -> None:
    task = TaskRead(
        id=1,
        user_id=1,
        title="Submit assignment",
        status="pending",
        priority="high",
        due_date=datetime(
            2026,
            7,
            18,
            23,
            0,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        ),
        created_at=datetime(2026, 7, 18, 10, 0),
        updated_at=datetime(2026, 7, 18, 10, 0),
    )

    assert task.due_date == datetime(
        2026, 7, 18, 23, 0, tzinfo=INDIA_TIMEZONE
    )


def test_task_read_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        TaskRead(
            id=1,
            user_id=1,
            title="Submit assignment",
            status="bad_status",
            priority="high",
            created_at=datetime(2026, 6, 14, 10, 0, 0),
            updated_at=datetime(2026, 6, 14, 10, 5, 0),
        )


def test_task_read_rejects_invalid_priority() -> None:
    with pytest.raises(ValidationError):
        TaskRead(
            id=1,
            user_id=1,
            title="Submit assignment",
            status="pending",
            priority="critical",
            created_at=datetime(2026, 6, 14, 10, 0, 0),
            updated_at=datetime(2026, 6, 14, 10, 5, 0),
        )
