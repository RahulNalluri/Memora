from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class HabitStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


class HabitFrequency(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class HabitScheduleMode(StrEnum):
    FIXED = "fixed"
    FLEXIBLE = "flexible"


class MonthlyOverflowPolicy(StrEnum):
    LAST_DAY = "last_day"
    SKIP = "skip"


class HabitAction(StrEnum):
    PAUSE = "pause"
    RESUME = "resume"
    ARCHIVE = "archive"


class HabitBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    title: str
    description: str | None = None
    frequency: HabitFrequency = HabitFrequency.DAILY
    schedule_mode: HabitScheduleMode | None = None
    target_count: int = Field(
        default=1,
        ge=1,
        le=100,
        description="Required completions for each frequency period.",
    )
    days_of_week: list[int] = Field(default_factory=list, max_length=7)
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    monthly_overflow_policy: MonthlyOverflowPolicy | None = None
    start_date: date | None = None
    end_date: date | None = None
    timezone: str = Field(default="UTC", max_length=100)
    reminder_times: list[time] = Field(default_factory=list, max_length=10)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        title = value.strip()

        if not title:
            raise ValueError("Habit title cannot be empty.")

        return title

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None

        description = value.strip()
        return description or None

    @field_validator("frequency", "schedule_mode", mode="before")
    @classmethod
    def normalize_enum_values(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("monthly_overflow_policy", mode="before")
    @classmethod
    def normalize_monthly_overflow_policy(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        timezone_name = value.strip()

        if not timezone_name:
            raise ValueError("Habit timezone cannot be empty.")

        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown habit timezone: {timezone_name}."
            ) from error

        return timezone_name

    @field_validator("days_of_week")
    @classmethod
    def normalize_days_of_week(cls, values: list[int]) -> list[int]:
        invalid_days = [day for day in values if day < 0 or day > 6]

        if invalid_days:
            raise ValueError(
                "Habit days_of_week values must be between 0 and 6."
            )

        return sorted(set(values))

    @field_validator("reminder_times")
    @classmethod
    def normalize_reminder_times(cls, values: list[time]) -> list[time]:
        for reminder_time in values:
            if reminder_time.tzinfo is not None:
                raise ValueError(
                    "Habit reminder_times must not include timezone offsets."
                )

        return sorted(set(values))

    @model_validator(mode="after")
    def validate_schedule(self):
        frequency = HabitFrequency(self.frequency)

        if (
            self.start_date is not None
            and self.end_date is not None
            and self.end_date < self.start_date
        ):
            raise ValueError(
                "Habit end_date cannot be earlier than start_date."
            )

        if frequency == HabitFrequency.DAILY:
            self._validate_daily_schedule()

        elif frequency == HabitFrequency.WEEKLY:
            self._validate_weekly_schedule()

        elif frequency == HabitFrequency.MONTHLY:
            self._validate_monthly_schedule()

        return self

    def _validate_daily_schedule(self) -> None:
        if self.schedule_mode is None:
            self.schedule_mode = HabitScheduleMode.FIXED.value

        if HabitScheduleMode(self.schedule_mode) != HabitScheduleMode.FIXED:
            raise ValueError(
                "Daily habits must use fixed schedule_mode."
            )

        if self.days_of_week:
            raise ValueError(
                "Daily habits cannot define days_of_week."
            )

        if self.day_of_month is not None:
            raise ValueError(
                "Daily habits cannot define day_of_month."
            )

        if self.monthly_overflow_policy is not None:
            raise ValueError(
                "Daily habits cannot define monthly_overflow_policy."
            )

    def _validate_weekly_schedule(self) -> None:
        if self.day_of_month is not None:
            raise ValueError(
                "Weekly habits cannot define day_of_month."
            )

        if self.monthly_overflow_policy is not None:
            raise ValueError(
                "Weekly habits cannot define monthly_overflow_policy."
            )

        if self.schedule_mode is None:
            self.schedule_mode = (
                HabitScheduleMode.FIXED.value
                if self.days_of_week
                else HabitScheduleMode.FLEXIBLE.value
            )

        schedule_mode = HabitScheduleMode(self.schedule_mode)

        if schedule_mode == HabitScheduleMode.FIXED and not self.days_of_week:
            raise ValueError(
                "Fixed weekly habits must define at least one weekday."
            )

        if schedule_mode == HabitScheduleMode.FLEXIBLE and self.days_of_week:
            raise ValueError(
                "Flexible weekly habits cannot define days_of_week."
            )

    def _validate_monthly_schedule(self) -> None:
        if self.days_of_week:
            raise ValueError(
                "Monthly habits cannot define days_of_week."
            )

        if self.schedule_mode is None:
            self.schedule_mode = (
                HabitScheduleMode.FIXED.value
                if self.day_of_month is not None
                else HabitScheduleMode.FLEXIBLE.value
            )

        schedule_mode = HabitScheduleMode(self.schedule_mode)

        if schedule_mode == HabitScheduleMode.FIXED:
            if self.day_of_month is None:
                raise ValueError(
                    "Fixed monthly habits must define day_of_month."
                )

            if self.monthly_overflow_policy is None:
                self.monthly_overflow_policy = (
                    MonthlyOverflowPolicy.LAST_DAY.value
                )

        if schedule_mode == HabitScheduleMode.FLEXIBLE:
            if self.day_of_month is not None:
                raise ValueError(
                    "Flexible monthly habits cannot define day_of_month."
                )

            if self.monthly_overflow_policy is not None:
                raise ValueError(
                    "Flexible monthly habits cannot define "
                    "monthly_overflow_policy."
                )


class HabitCreateRequest(HabitBase):
    source_message_id: int | None = None
    source_memory_id: int | None = None
    habit_metadata: dict[str, Any] | None = None


class HabitRead(HabitBase):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int
    user_id: int
    status: HabitStatus
    schedule_mode: HabitScheduleMode
    start_date: date
    current_streak: int = Field(ge=0)
    longest_streak: int = Field(ge=0)
    total_completions: int = Field(ge=0)
    source_message_id: int | None = None
    source_memory_id: int | None = None
    created_at: datetime
    updated_at: datetime
    paused_at: datetime | None = None
    archived_at: datetime | None = None
    habit_metadata: dict[str, Any] | None = None


class HabitListQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    status: HabitStatus | None = None
    frequency: HabitFrequency | None = None
    schedule_mode: HabitScheduleMode | None = None
    include_archived: bool = False
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator(
        "status",
        "frequency",
        "schedule_mode",
        mode="before",
    )
    @classmethod
    def normalize_filters(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value


class HabitUpdateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    action: HabitAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value