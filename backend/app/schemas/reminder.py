from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReminderStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class ReminderPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class ReminderAction(StrEnum):
    COMPLETE = "complete"
    MARK_PENDING = "mark_pending"
    ARCHIVE = "archive"


class ReminderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", use_enum_values=True)

    id: int
    user_id: int
    title: str
    note: str | None = None
    status: ReminderStatus
    priority: ReminderPriority
    due_at: datetime
    source_message_id: int | None = None
    source_memory_id: int | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    archived_at: datetime | None = None
    reminder_metadata: dict[str, Any] | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Reminder title cannot be empty.")
        return title

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None

        note = value.strip()
        return note or None

    @field_validator(
        "due_at",
        "created_at",
        "updated_at",
        "completed_at",
        "archived_at",
    )
    @classmethod
    def expose_timestamps_as_utc(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=UTC)

        return value.astimezone(UTC)


class ReminderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    title: str
    note: str | None = None
    due_at: datetime
    priority: ReminderPriority = ReminderPriority.MEDIUM
    source_message_id: int | None = None
    source_memory_id: int | None = None
    reminder_metadata: dict[str, Any] | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Reminder title cannot be empty.")
        return title

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None

        note = value.strip()
        return note or None

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_priority(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("due_at")
    @classmethod
    def validate_due_at_is_future(cls, value: datetime) -> datetime:
        now = datetime.now(UTC)

        if value.tzinfo is None:
            comparable_due_at = value.replace(tzinfo=UTC)
        else:
            comparable_due_at = value.astimezone(UTC)

        if comparable_due_at <= now:
            raise ValueError("Reminder due_at must be in the future.")

        return value


class ReminderListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    status: ReminderStatus | None = None
    priority: ReminderPriority | None = None
    due_before: datetime | None = None
    due_after: datetime | None = None
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_priority(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value


class ReminderUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    action: ReminderAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value
