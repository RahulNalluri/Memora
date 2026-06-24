from __future__ import annotations

from datetime import date, datetime, time
from typing import Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.schemas.habit import HabitFrequency, HabitScheduleMode
from backend.app.schemas.habit_completion import HabitCompletionStatus


class HabitDashboardItemRead(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    habit_id: int = Field(gt=0)
    completion_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=1, max_length=255)
    frequency: HabitFrequency
    schedule_mode: HabitScheduleMode
    timezone: str = Field(min_length=1, max_length=100)

    period_start: date
    period_end: date
    status: HabitCompletionStatus

    completion_count: int = Field(ge=0)
    target_count: int = Field(ge=1)
    progress_percentage: float = Field(ge=0, le=100)

    current_streak: int = Field(ge=0)
    longest_streak: int = Field(ge=0)
    reminder_times: list[time] = Field(default_factory=list, max_length=10)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        title = value.strip()

        if not title:
            raise ValueError("Habit dashboard title cannot be empty.")

        return title

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        timezone_name = value.strip()

        if not timezone_name:
            raise ValueError("Habit dashboard timezone cannot be empty.")

        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown habit dashboard timezone: {timezone_name}."
            ) from error

        return timezone_name

    @field_validator("reminder_times")
    @classmethod
    def normalize_reminder_times(cls, values: list[time]) -> list[time]:
        for reminder_time in values:
            if reminder_time.tzinfo is not None:
                raise ValueError(
                    "Habit dashboard reminder_times must not include "
                    "timezone offsets."
                )

        return sorted(set(values))

    @model_validator(mode="after")
    def validate_dashboard_item(self) -> Self:
        status = HabitCompletionStatus(self.status)

        if self.period_end < self.period_start:
            raise ValueError(
                "Habit dashboard period_end cannot be earlier than "
                "period_start."
            )

        if self.longest_streak < self.current_streak:
            raise ValueError(
                "Habit longest_streak cannot be lower than current_streak."
            )

        expected_percentage = round(
            min(
                (self.completion_count / self.target_count) * 100,
                100.0,
            ),
            2,
        )

        if abs(self.progress_percentage - expected_percentage) > 0.01:
            raise ValueError(
                "Habit progress_percentage does not match its "
                "completion count."
            )

        if status == HabitCompletionStatus.COMPLETED:
            if self.completion_count < self.target_count:
                raise ValueError(
                    "Completed dashboard items must meet their target count."
                )

            if abs(self.progress_percentage - 100.0) > 0.01:
                raise ValueError(
                    "Completed dashboard items must have 100 percent progress."
                )

        return self


class HabitDashboardRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of_date: date
    generated_at: datetime

    active_habits: int = Field(ge=0)
    due_on_date: int = Field(ge=0)
    completed_due: int = Field(ge=0)
    pending_due: int = Field(ge=0)
    missed_due: int = Field(ge=0)
    skipped_due: int = Field(ge=0)

    best_current_streak: int = Field(ge=0)
    total_completions: int = Field(ge=0)

    items: list[HabitDashboardItemRead] = Field(default_factory=list)

    @field_validator("generated_at")
    @classmethod
    def validate_generated_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "Habit dashboard generated_at must be timezone-aware."
            )

        return value

    @model_validator(mode="after")
    def validate_dashboard_totals(self) -> Self:
        status_total = (
            self.completed_due
            + self.pending_due
            + self.missed_due
            + self.skipped_due
        )

        if status_total != self.due_on_date:
            raise ValueError(
                "Habit dashboard status counts must equal due_on_date."
            )

        if self.due_on_date != len(self.items):
            raise ValueError(
                "Habit dashboard due_on_date must equal the number of items."
            )

        if self.due_on_date > self.active_habits:
            raise ValueError(
                "Habit dashboard due_on_date cannot exceed active_habits."
            )

        habit_ids = [item.habit_id for item in self.items]

        if len(habit_ids) != len(set(habit_ids)):
            raise ValueError(
                "Habit dashboard cannot contain duplicate habits."
            )

        if self.items:
            highest_item_streak = max(
                item.current_streak for item in self.items
            )

            if self.best_current_streak < highest_item_streak:
                raise ValueError(
                    "Dashboard best_current_streak cannot be lower than an "
                    "included habit streak."
                )

        return self