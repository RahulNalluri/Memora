from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.core.datetime import (
    INDIA_TIMEZONE,
    to_india_time,
    to_utc,
)


class NotificationStatus(StrEnum):
    PENDING = "pending"
    DELIVERED = "delivered"
    READ = "read"
    ARCHIVED = "archived"
    FAILED = "failed"


class NotificationPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class NotificationType(StrEnum):
    REMINDER = "reminder"
    TASK = "task"
    HABIT = "habit"
    BIRTHDAY = "birthday"
    DAILY_BRIEFING = "daily_briefing"
    SYSTEM = "system"


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    BROWSER = "browser"
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    SYSTEM = "system"


class NotificationAction(StrEnum):
    MARK_PENDING = "mark_pending"
    MARK_DELIVERED = "mark_delivered"
    MARK_READ = "mark_read"
    ARCHIVE = "archive"
    MARK_FAILED = "mark_failed"


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", use_enum_values=True)

    id: int
    user_id: int
    title: str
    message: str
    notification_type: NotificationType
    notification_channel: NotificationChannel
    status: NotificationStatus
    priority: NotificationPriority
    scheduled_for: datetime | None = None
    expires_at: datetime | None = None
    delivered_at: datetime | None = None
    read_at: datetime | None = None
    archived_at: datetime | None = None
    failed_at: datetime | None = None
    last_attempted_at: datetime | None = None
    delivery_attempts: int = Field(default=0, ge=0)
    error_message: str | None = None
    recipient: str | None = None
    source_message_id: int | None = None
    source_reminder_id: int | None = None
    source_task_id: int | None = None
    source_habit_id: int | None = None
    source_birthday_id: int | None = None
    source_memory_id: int | None = None
    created_at: datetime
    updated_at: datetime
    notification_metadata: dict[str, Any] | None = None

    @field_validator(
        "scheduled_for",
        "expires_at",
        "delivered_at",
        "read_at",
        "archived_at",
        "failed_at",
        "last_attempted_at",
        "created_at",
        "updated_at",
    )
    @classmethod
    def normalize_utc_datetimes(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        return to_india_time(value)

    @field_validator("title", "message")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned_value = value.strip()

        if not cleaned_value:
            raise ValueError("Notification title and message cannot be empty.")

        return cleaned_value

    @field_validator("error_message", "recipient")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned_value = value.strip()
        return cleaned_value or None


class NotificationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    title: str
    message: str
    notification_type: NotificationType
    notification_channel: NotificationChannel = NotificationChannel.IN_APP
    priority: NotificationPriority = NotificationPriority.MEDIUM
    scheduled_for: datetime | None = None
    expires_at: datetime | None = None
    recipient: str | None = None
    source_message_id: int | None = None
    source_reminder_id: int | None = None
    source_task_id: int | None = None
    source_habit_id: int | None = None
    source_birthday_id: int | None = None
    source_memory_id: int | None = None
    notification_metadata: dict[str, Any] | None = None

    @field_validator(
        "scheduled_for",
        "expires_at",
    )
    @classmethod
    def normalize_utc_datetimes(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        return to_utc(value, naive_timezone=INDIA_TIMEZONE)

    @field_validator("title", "message")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        cleaned_value = value.strip()

        if not cleaned_value:
            raise ValueError("Notification title and message cannot be empty.")

        return cleaned_value

    @field_validator("recipient")
    @classmethod
    def normalize_recipient(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned_value = value.strip()
        return cleaned_value or None

    @field_validator(
        "notification_type",
        "notification_channel",
        "priority",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value


class NotificationListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    status: NotificationStatus | None = None
    notification_type: NotificationType | None = None
    notification_channel: NotificationChannel | None = None
    priority: NotificationPriority | None = None
    include_archived: bool = False
    include_expired: bool = False
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator(
        "status",
        "notification_type",
        "notification_channel",
        "priority",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value


class NotificationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    action: NotificationAction
    error_message: str | None = None

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("error_message")
    @classmethod
    def normalize_error_message(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned_value = value.strip()
        return cleaned_value or None
