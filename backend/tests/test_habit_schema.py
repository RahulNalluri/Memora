from datetime import date, datetime, time

import pytest
from pydantic import ValidationError

from backend.app.schemas.habit import (
    HabitCreateRequest,
    HabitListQuery,
    HabitRead,
    HabitUpdateRequest,
)


def test_daily_habit_defaults_to_fixed_schedule() -> None:
    request = HabitCreateRequest(
        title="Drink water",
        target_count=8,
        timezone="Asia/Kolkata",
    )

    assert request.frequency == "daily"
    assert request.schedule_mode == "fixed"
    assert request.target_count == 8
    assert request.start_date is None


def test_weekly_habit_with_days_defaults_to_fixed_schedule() -> None:
    request = HabitCreateRequest(
        title="Exercise",
        frequency="weekly",
        days_of_week=[4, 0, 2, 2],
    )

    assert request.schedule_mode == "fixed"
    assert request.days_of_week == [0, 2, 4]


def test_weekly_habit_without_days_defaults_to_flexible_schedule() -> None:
    request = HabitCreateRequest(
        title="Exercise three times",
        frequency="weekly",
        target_count=3,
    )

    assert request.schedule_mode == "flexible"
    assert request.days_of_week == []


def test_fixed_weekly_habit_requires_weekday() -> None:
    with pytest.raises(
        ValidationError,
        match="Fixed weekly habits must define at least one weekday",
    ):
        HabitCreateRequest(
            title="Exercise",
            frequency="weekly",
            schedule_mode="fixed",
        )


def test_flexible_weekly_habit_rejects_weekdays() -> None:
    with pytest.raises(
        ValidationError,
        match="Flexible weekly habits cannot define days_of_week",
    ):
        HabitCreateRequest(
            title="Exercise",
            frequency="weekly",
            schedule_mode="flexible",
            days_of_week=[0, 2],
        )


def test_monthly_habit_with_day_defaults_to_fixed_schedule() -> None:
    request = HabitCreateRequest(
        title="Review goals",
        frequency="monthly",
        day_of_month=31,
    )

    assert request.schedule_mode == "fixed"
    assert request.day_of_month == 31
    assert request.monthly_overflow_policy == "last_day"


def test_monthly_habit_without_day_defaults_to_flexible_schedule() -> None:
    request = HabitCreateRequest(
        title="Read one book",
        frequency="monthly",
        target_count=1,
    )

    assert request.schedule_mode == "flexible"
    assert request.day_of_month is None
    assert request.monthly_overflow_policy is None


def test_fixed_monthly_habit_requires_day_of_month() -> None:
    with pytest.raises(
        ValidationError,
        match="Fixed monthly habits must define day_of_month",
    ):
        HabitCreateRequest(
            title="Review goals",
            frequency="monthly",
            schedule_mode="fixed",
        )


def test_flexible_monthly_habit_rejects_day_of_month() -> None:
    with pytest.raises(
        ValidationError,
        match="Flexible monthly habits cannot define day_of_month",
    ):
        HabitCreateRequest(
            title="Read one book",
            frequency="monthly",
            schedule_mode="flexible",
            day_of_month=1,
        )


def test_monthly_habit_accepts_skip_overflow_policy() -> None:
    request = HabitCreateRequest(
        title="Monthly review",
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="skip",
    )

    assert request.monthly_overflow_policy == "skip"


def test_daily_habit_rejects_flexible_schedule() -> None:
    with pytest.raises(
        ValidationError,
        match="Daily habits must use fixed schedule_mode",
    ):
        HabitCreateRequest(
            title="Drink water",
            schedule_mode="flexible",
        )


def test_habit_normalizes_text_and_reminder_times() -> None:
    request = HabitCreateRequest(
        title="  Read  ",
        description="  Read every evening.  ",
        reminder_times=[time(18, 0), time(9, 0), time(18, 0)],
    )

    assert request.title == "Read"
    assert request.description == "Read every evening."
    assert request.reminder_times == [time(9, 0), time(18, 0)]


def test_habit_rejects_empty_title() -> None:
    with pytest.raises(ValidationError, match="Habit title cannot be empty"):
        HabitCreateRequest(title="   ")


def test_habit_rejects_unknown_timezone() -> None:
    with pytest.raises(
        ValidationError,
        match="Unknown habit timezone",
    ):
        HabitCreateRequest(
            title="Read",
            timezone="Invalid/Timezone",
        )


def test_habit_rejects_timezone_aware_reminder_time() -> None:
    with pytest.raises(
        ValidationError,
        match="reminder_times must not include timezone offsets",
    ):
        HabitCreateRequest(
            title="Exercise",
            reminder_times=["09:00:00+05:30"],
        )


def test_habit_rejects_invalid_date_range() -> None:
    with pytest.raises(
        ValidationError,
        match="end_date cannot be earlier than start_date",
    ):
        HabitCreateRequest(
            title="Exercise",
            start_date=date(2026, 6, 10),
            end_date=date(2026, 6, 1),
        )


def test_habit_rejects_invalid_weekday() -> None:
    with pytest.raises(
        ValidationError,
        match="days_of_week values must be between 0 and 6",
    ):
        HabitCreateRequest(
            title="Exercise",
            frequency="weekly",
            days_of_week=[7],
        )


def test_habit_list_query_normalizes_filters() -> None:
    query = HabitListQuery(
        status="ACTIVE",
        frequency="WEEKLY",
        schedule_mode="FLEXIBLE",
        include_archived=True,
        limit=25,
    )

    assert query.status == "active"
    assert query.frequency == "weekly"
    assert query.schedule_mode == "flexible"
    assert query.include_archived is True
    assert query.limit == 25


def test_habit_update_request_normalizes_action() -> None:
    request = HabitUpdateRequest(action="PAUSE")

    assert request.action == "pause"


def test_habit_read_accepts_valid_data() -> None:
    habit = HabitRead(
        id=1,
        user_id=1,
        title="Exercise",
        status="active",
        frequency="weekly",
        schedule_mode="fixed",
        target_count=3,
        days_of_week=[0, 2, 4],
        start_date=date(2026, 6, 1),
        timezone="Asia/Kolkata",
        reminder_times=[time(7, 0)],
        current_streak=4,
        longest_streak=10,
        total_completions=20,
        created_at=datetime(2026, 6, 1, 8, 0),
        updated_at=datetime(2026, 6, 22, 8, 0),
    )

    assert habit.status == "active"
    assert habit.schedule_mode == "fixed"
    assert habit.current_streak == 4
    assert habit.longest_streak == 10
    assert habit.total_completions == 20