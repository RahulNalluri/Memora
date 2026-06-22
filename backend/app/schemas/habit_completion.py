from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class HabitCompletionStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    MISSED = "missed"
    SKIPPED = "skipped"


class HabitCompletionAction(StrEnum):
    INCREMENT = "increment"
    DECREMENT = "decrement"
    COMPLETE = "complete"
    MARK_MISSED = "mark_missed"
    SKIP = "skip"
    RESET = "reset"


class HabitCompletionCreateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    period_date: date | None = None
    initial_count: int = Field(default=0, ge=0, le=100)
    note: str | None = Field(default=None, max_length=1000)
    completion_metadata: dict[str, Any] | None = None

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None

        note = value.strip()
        return note or None


class HabitCompletionUpdateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    action: HabitCompletionAction
    amount: int | None = Field(default=None, ge=1, le=100)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None

        note = value.strip()
        return note or None

    @model_validator(mode="after")
    def validate_action_amount(self):
        action = HabitCompletionAction(self.action)
        count_actions = {
            HabitCompletionAction.INCREMENT,
            HabitCompletionAction.DECREMENT,
        }

        if action in count_actions and self.amount is None:
            self.amount = 1

        if action not in count_actions and self.amount is not None:
            raise ValueError(
                "Habit completion amount is only allowed for "
                "increment and decrement actions."
            )

        return self


class HabitCompletionRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int
    habit_id: int
    user_id: int
    period_start: date
    period_end: date
    status: HabitCompletionStatus
    completion_count: int = Field(ge=0)
    target_count_snapshot: int = Field(ge=1)
    completed_at: datetime | None = None
    missed_at: datetime | None = None
    note: str | None = None
    created_at: datetime
    updated_at: datetime
    completion_metadata: dict[str, Any] | None = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None

        note = value.strip()
        return note or None

    @model_validator(mode="after")
    def validate_completion_state(self):
        status = HabitCompletionStatus(self.status)

        if self.period_end < self.period_start:
            raise ValueError(
                "Habit completion period_end cannot be earlier than "
                "period_start."
            )

        if status == HabitCompletionStatus.COMPLETED:
            if self.completed_at is None:
                raise ValueError(
                    "Completed habit records require completed_at."
                )

            if self.completion_count < self.target_count_snapshot:
                raise ValueError(
                    "Completed habit records must meet their target count."
                )

        elif self.completed_at is not None:
            raise ValueError(
                "Only completed habit records may define completed_at."
            )

        if status == HabitCompletionStatus.MISSED:
            if self.missed_at is None:
                raise ValueError(
                    "Missed habit records require missed_at."
                )

        elif self.missed_at is not None:
            raise ValueError(
                "Only missed habit records may define missed_at."
            )

        return self


class HabitCompletionListQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    status: HabitCompletionStatus | None = None
    period_after: date | None = None
    period_before: date | None = None
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_period_range(self):
        if (
            self.period_after is not None
            and self.period_before is not None
            and self.period_after > self.period_before
        ):
            raise ValueError(
                "Habit completion period_after cannot be later than "
                "period_before."
            )

        return self