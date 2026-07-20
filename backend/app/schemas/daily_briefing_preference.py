from __future__ import annotations

from datetime import datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from backend.app.core.datetime import to_india_time


class DailyBriefingScheduleType(StrEnum):
    DAILY = "daily"
    WEEKDAYS = "weekdays"


class DailyBriefingNotificationChannel(StrEnum):
    IN_APP = "in_app"
    PUSH = "push"
    EMAIL = "email"


def validate_delivery_time(value: time | None) -> time | None:
    if value is None:
        return None

    if value.tzinfo is not None and value.utcoffset() is not None:
        raise ValueError("delivery_time must be timezone-naive.")

    if value.second != 0 or value.microsecond != 0:
        raise ValueError("delivery_time must use minute precision.")

    return value


def validate_timezone(value: str | None) -> str | None:
    if value is None:
        return None

    timezone_name = value.strip()

    if not timezone_name:
        raise ValueError("timezone cannot be empty.")

    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Unknown timezone: {timezone_name}") from error

    return timezone_name


def normalize_account_ids(value: list[int]) -> list[int]:
    return list(dict.fromkeys(value))


class DailyBriefingPreferenceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    delivery_time: time
    timezone: str = "Asia/Kolkata"
    schedule_type: DailyBriefingScheduleType = (
        DailyBriefingScheduleType.DAILY
    )
    enabled: bool = True
    notification_channel: DailyBriefingNotificationChannel = (
        DailyBriefingNotificationChannel.IN_APP
    )
    selected_email_account_ids: list[int] = Field(default_factory=list)

    _validate_delivery_time = field_validator("delivery_time")(
        validate_delivery_time
    )
    _validate_timezone = field_validator("timezone")(validate_timezone)

    @field_validator(
        "schedule_type",
        "notification_channel",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("selected_email_account_ids")
    @classmethod
    def validate_account_ids(cls, value: list[int]) -> list[int]:
        if any(account_id <= 0 for account_id in value):
            raise ValueError("Email account IDs must be positive.")

        return normalize_account_ids(value)


class DailyBriefingPreferenceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    delivery_time: time | None = None
    timezone: str | None = None
    schedule_type: DailyBriefingScheduleType | None = None
    enabled: bool | None = None
    notification_channel: DailyBriefingNotificationChannel | None = None
    selected_email_account_ids: list[int] | None = None

    _validate_delivery_time = field_validator("delivery_time")(
        validate_delivery_time
    )
    _validate_timezone = field_validator("timezone")(validate_timezone)

    @field_validator(
        "schedule_type",
        "notification_channel",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("selected_email_account_ids")
    @classmethod
    def validate_account_ids(
        cls,
        value: list[int] | None,
    ) -> list[int] | None:
        if value is None:
            return None

        if any(account_id <= 0 for account_id in value):
            raise ValueError("Email account IDs must be positive.")

        return normalize_account_ids(value)

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one preference field is required.")

        null_fields = [
            field_name
            for field_name in self.model_fields_set
            if getattr(self, field_name) is None
        ]
        if null_fields:
            fields = ", ".join(sorted(null_fields))
            raise ValueError(f"Preference fields cannot be null: {fields}.")

        return self


class DailyBriefingEmailAccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    provider: str
    email_address: str
    display_name: str | None = None
    status: str


class DailyBriefingPreferenceRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int
    user_id: int
    delivery_time: time
    timezone: str
    schedule_type: DailyBriefingScheduleType
    enabled: bool
    notification_channel: DailyBriefingNotificationChannel
    selected_email_accounts: list[DailyBriefingEmailAccountRead] = Field(
        default_factory=list
    )
    last_generated_at: datetime | None = None
    next_run_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    _validate_delivery_time = field_validator("delivery_time")(
        validate_delivery_time
    )
    _validate_timezone = field_validator("timezone")(validate_timezone)

    @field_validator(
        "schedule_type",
        "notification_channel",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator(
        "last_generated_at",
        "next_run_at",
        "created_at",
        "updated_at",
        mode="before",
    )
    @classmethod
    def present_timestamps_in_ist(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        return to_india_time(value)
