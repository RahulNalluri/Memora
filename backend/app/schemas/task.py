from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.core.datetime import to_india_time


class TaskStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class TaskPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TaskAction(StrEnum):
    COMPLETE = "complete"
    MARK_PENDING = "mark_pending"
    ARCHIVE = "archive"


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", use_enum_values=True)

    id: int
    user_id: int
    title: str
    description: str | None = None
    status: TaskStatus
    priority: TaskPriority
    due_date: datetime | None = None
    category: str | None = None
    source_message_id: int | None = None
    source_memory_id: int | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    archived_at: datetime | None = None
    task_metadata: dict[str, Any] | None = None

    @field_validator(
        "due_date",
        "created_at",
        "updated_at",
        "completed_at",
        "archived_at",
    )
    @classmethod
    def normalize_utc_datetimes(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        return to_india_time(value)


class TaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    action: TaskAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value
