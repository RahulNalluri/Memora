from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from backend.app.schemas.habit import (
    HabitFrequency,
    HabitScheduleMode,
    HabitStatus,
)


class HabitLifecycleState(StrEnum):
    NOT_STARTED = "not_started"
    ACTIVE = "active"
    ENDED = "ended"


class HabitPeriodStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    MISSED = "missed"
    SKIPPED = "skipped"


class HabitProgressRead(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    habit_id: int
    user_id: int
    as_of_date: date
    habit_status: HabitStatus
    lifecycle_state: HabitLifecycleState
    frequency: HabitFrequency
    schedule_mode: HabitScheduleMode

    period_start: date | None = None
    period_end: date | None = None
    period_status: HabitPeriodStatus | None = None

    completion_count: int = Field(default=0, ge=0)
    target_count: int = Field(ge=1)
    progress_percentage: float = Field(default=0.0, ge=0, le=100)

    current_streak: int = Field(default=0, ge=0)
    longest_streak: int = Field(default=0, ge=0)
    total_completed_periods: int = Field(default=0, ge=0)
    total_missed_periods: int = Field(default=0, ge=0)
    total_skipped_periods: int = Field(default=0, ge=0)
    total_tracked_periods: int = Field(default=0, ge=0)

    @field_validator(
        "habit_status",
        "lifecycle_state",
        "frequency",
        "schedule_mode",
        "period_status",
        mode="before",
    )
    @classmethod
    def normalize_enum_values(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_progress(self):
        self._validate_period_fields()
        self._validate_progress_percentage()
        self._validate_period_status()
        self._validate_streaks()
        self._validate_period_totals()
        self._validate_lifecycle_state()

        return self

    def _validate_period_fields(self) -> None:
        period_values = (
            self.period_start,
            self.period_end,
            self.period_status,
        )
        defined_values = sum(value is not None for value in period_values)

        if defined_values not in {0, 3}:
            raise ValueError(
                "Habit progress period_start, period_end, and "
                "period_status must be provided together."
            )

        if (
            self.period_start is not None
            and self.period_end is not None
            and self.period_end < self.period_start
        ):
            raise ValueError(
                "Habit progress period_end cannot be earlier than "
                "period_start."
            )

        if defined_values == 0:
            if self.completion_count != 0:
                raise ValueError(
                    "Habit progress without a current period must have "
                    "completion_count equal to zero."
                )

            if abs(self.progress_percentage) > 0.01:
                raise ValueError(
                    "Habit progress without a current period must have "
                    "progress_percentage equal to zero."
                )

    def _validate_progress_percentage(self) -> None:
        expected_percentage = round(
            min(
                100.0,
                (self.completion_count / self.target_count) * 100,
            ),
            2,
        )

        if abs(self.progress_percentage - expected_percentage) > 0.01:
            raise ValueError(
                "Habit progress_percentage does not match "
                "completion_count and target_count."
            )

    def _validate_period_status(self) -> None:
        if self.period_status is None:
            return

        period_status = HabitPeriodStatus(self.period_status)

        if period_status == HabitPeriodStatus.COMPLETED:
            if self.completion_count < self.target_count:
                raise ValueError(
                    "Completed habit periods must meet their target count."
                )

            if abs(self.progress_percentage - 100.0) > 0.01:
                raise ValueError(
                    "Completed habit periods must have 100 percent progress."
                )

        if period_status in {
            HabitPeriodStatus.PENDING,
            HabitPeriodStatus.MISSED,
        }:
            if self.completion_count >= self.target_count:
                raise ValueError(
                    "Pending or missed habit periods cannot meet or exceed "
                    "their target count."
                )

    def _validate_streaks(self) -> None:
        if self.longest_streak < self.current_streak:
            raise ValueError(
                "Habit longest_streak cannot be lower than current_streak."
            )

    def _validate_period_totals(self) -> None:
        expected_total = (
            self.total_completed_periods
            + self.total_missed_periods
            + self.total_skipped_periods
        )

        if self.total_tracked_periods != expected_total:
            raise ValueError(
                "Habit total_tracked_periods must equal completed, missed, "
                "and skipped period totals."
            )

    def _validate_lifecycle_state(self) -> None:
        lifecycle_state = HabitLifecycleState(self.lifecycle_state)

        if lifecycle_state != HabitLifecycleState.NOT_STARTED:
            return

        if self.period_start is not None:
            raise ValueError(
                "A not-started habit cannot have current period data."
            )

        historical_values = (
            self.current_streak,
            self.longest_streak,
            self.total_completed_periods,
            self.total_missed_periods,
            self.total_skipped_periods,
            self.total_tracked_periods,
        )

        if any(value != 0 for value in historical_values):
            raise ValueError(
                "A not-started habit cannot have progress history."
            )