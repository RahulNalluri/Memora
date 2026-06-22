from datetime import date

import pytest
from pydantic import ValidationError

from backend.app.schemas.habit_progress import HabitProgressRead


def valid_progress_data() -> dict:
    return {
        "habit_id": 1,
        "user_id": 1,
        "as_of_date": date(2026, 6, 22),
        "habit_status": "active",
        "lifecycle_state": "active",
        "frequency": "daily",
        "schedule_mode": "fixed",
        "period_start": date(2026, 6, 22),
        "period_end": date(2026, 6, 22),
        "period_status": "pending",
        "completion_count": 1,
        "target_count": 8,
        "progress_percentage": 12.5,
        "current_streak": 4,
        "longest_streak": 10,
        "total_completed_periods": 20,
        "total_missed_periods": 2,
        "total_skipped_periods": 1,
        "total_tracked_periods": 23,
    }


def test_habit_progress_accepts_active_period() -> None:
    progress = HabitProgressRead(**valid_progress_data())

    assert progress.lifecycle_state == "active"
    assert progress.period_status == "pending"
    assert progress.progress_percentage == 12.5
    assert progress.total_tracked_periods == 23


def test_habit_progress_normalizes_and_validates_enums() -> None:
    data = valid_progress_data()
    data.update(
        {
            "habit_status": "ACTIVE",
            "lifecycle_state": "ACTIVE",
            "frequency": "DAILY",
            "schedule_mode": "FIXED",
            "period_status": "PENDING",
        }
    )

    progress = HabitProgressRead(**data)

    assert progress.habit_status == "active"
    assert progress.lifecycle_state == "active"
    assert progress.frequency == "daily"
    assert progress.schedule_mode == "fixed"
    assert progress.period_status == "pending"


def test_progress_rejects_invalid_frequency() -> None:
    data = valid_progress_data()
    data["frequency"] = "yearly"

    with pytest.raises(ValidationError):
        HabitProgressRead(**data)


def test_not_started_habit_accepts_empty_history() -> None:
    data = valid_progress_data()
    data.update(
        {
            "lifecycle_state": "not_started",
            "period_start": None,
            "period_end": None,
            "period_status": None,
            "completion_count": 0,
            "progress_percentage": 0,
            "current_streak": 0,
            "longest_streak": 0,
            "total_completed_periods": 0,
            "total_missed_periods": 0,
            "total_skipped_periods": 0,
            "total_tracked_periods": 0,
        }
    )

    progress = HabitProgressRead(**data)

    assert progress.lifecycle_state == "not_started"
    assert progress.period_start is None


def test_not_started_habit_rejects_progress_history() -> None:
    data = valid_progress_data()
    data.update(
        {
            "lifecycle_state": "not_started",
            "period_start": None,
            "period_end": None,
            "period_status": None,
            "completion_count": 0,
            "progress_percentage": 0,
        }
    )

    with pytest.raises(
        ValidationError,
        match="cannot have progress history",
    ):
        HabitProgressRead(**data)


def test_progress_requires_complete_period_fields() -> None:
    data = valid_progress_data()
    data["period_status"] = None

    with pytest.raises(
        ValidationError,
        match="must be provided together",
    ):
        HabitProgressRead(**data)


def test_progress_rejects_invalid_period_range() -> None:
    data = valid_progress_data()
    data["period_start"] = date(2026, 6, 23)
    data["period_end"] = date(2026, 6, 22)

    with pytest.raises(
        ValidationError,
        match="period_end cannot be earlier",
    ):
        HabitProgressRead(**data)


def test_progress_without_period_requires_zero_count() -> None:
    data = valid_progress_data()
    data.update(
        {
            "lifecycle_state": "ended",
            "period_start": None,
            "period_end": None,
            "period_status": None,
            "completion_count": 1,
            "progress_percentage": 12.5,
        }
    )

    with pytest.raises(
        ValidationError,
        match="completion_count equal to zero",
    ):
        HabitProgressRead(**data)


def test_progress_percentage_must_match_counts() -> None:
    data = valid_progress_data()
    data["progress_percentage"] = 90

    with pytest.raises(
        ValidationError,
        match="does not match",
    ):
        HabitProgressRead(**data)


def test_progress_percentage_is_capped_at_one_hundred() -> None:
    data = valid_progress_data()
    data.update(
        {
            "period_status": "completed",
            "completion_count": 10,
            "target_count": 8,
            "progress_percentage": 100,
        }
    )

    progress = HabitProgressRead(**data)

    assert progress.progress_percentage == 100


def test_completed_percentage_uses_float_tolerance() -> None:
    data = valid_progress_data()
    data.update(
        {
            "period_status": "completed",
            "completion_count": 8,
            "target_count": 8,
            "progress_percentage": 99.995,
        }
    )

    progress = HabitProgressRead(**data)

    assert progress.period_status == "completed"


def test_completed_period_must_meet_target() -> None:
    data = valid_progress_data()
    data["period_status"] = "completed"

    with pytest.raises(
        ValidationError,
        match="must meet their target count",
    ):
        HabitProgressRead(**data)


def test_pending_period_cannot_meet_target() -> None:
    data = valid_progress_data()
    data.update(
        {
            "period_status": "pending",
            "completion_count": 8,
            "target_count": 8,
            "progress_percentage": 100,
        }
    )

    with pytest.raises(
        ValidationError,
        match="cannot meet or exceed",
    ):
        HabitProgressRead(**data)


def test_skipped_period_can_preserve_partial_progress() -> None:
    data = valid_progress_data()
    data.update(
        {
            "period_status": "skipped",
            "completion_count": 3,
            "target_count": 8,
            "progress_percentage": 37.5,
        }
    )

    progress = HabitProgressRead(**data)

    assert progress.period_status == "skipped"
    assert progress.completion_count == 3


def test_progress_rejects_longest_streak_below_current() -> None:
    data = valid_progress_data()
    data["current_streak"] = 11
    data["longest_streak"] = 10

    with pytest.raises(
        ValidationError,
        match="longest_streak cannot be lower",
    ):
        HabitProgressRead(**data)


def test_total_tracked_periods_must_match_status_totals() -> None:
    data = valid_progress_data()
    data["total_tracked_periods"] = 99

    with pytest.raises(
        ValidationError,
        match="must equal completed",
    ):
        HabitProgressRead(**data)


def test_ended_habit_accepts_no_current_period() -> None:
    data = valid_progress_data()
    data.update(
        {
            "lifecycle_state": "ended",
            "period_start": None,
            "period_end": None,
            "period_status": None,
            "completion_count": 0,
            "progress_percentage": 0,
        }
    )

    progress = HabitProgressRead(**data)

    assert progress.lifecycle_state == "ended"
    assert progress.period_status is None


def test_archived_habit_can_still_have_active_date_range() -> None:
    data = valid_progress_data()
    data["habit_status"] = "archived"
    data["lifecycle_state"] = "active"

    progress = HabitProgressRead(**data)

    assert progress.habit_status == "archived"
    assert progress.lifecycle_state == "active"