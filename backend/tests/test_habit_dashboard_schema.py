from datetime import UTC, date, datetime, time

import pytest
from pydantic import ValidationError

from backend.app.schemas.habit_dashboard import (
    HabitDashboardItemRead,
    HabitDashboardRead,
)


def valid_item_data() -> dict:
    return {
        "habit_id": 1,
        "completion_id": None,
        "title": "Exercise",
        "frequency": "daily",
        "schedule_mode": "fixed",
        "timezone": "UTC",
        "period_start": date(2026, 6, 24),
        "period_end": date(2026, 6, 24),
        "status": "pending",
        "completion_count": 1,
        "target_count": 4,
        "progress_percentage": 25,
        "current_streak": 3,
        "longest_streak": 7,
        "reminder_times": [time(7, 0), time(18, 0)],
    }


def valid_dashboard_data() -> dict:
    return {
        "as_of_date": date(2026, 6, 24),
        "generated_at": datetime(2026, 6, 24, 10, 0, tzinfo=UTC),
        "active_habits": 2,
        "due_on_date": 1,
        "completed_due": 0,
        "pending_due": 1,
        "missed_due": 0,
        "skipped_due": 0,
        "best_current_streak": 3,
        "total_completions": 12,
        "items": [valid_item_data()],
    }


def test_dashboard_item_accepts_valid_data() -> None:
    item = HabitDashboardItemRead(**valid_item_data())

    assert item.habit_id == 1
    assert item.status == "pending"
    assert item.progress_percentage == 25
    assert item.completion_id is None


def test_dashboard_item_normalizes_text_and_reminder_times() -> None:
    data = valid_item_data()
    data["title"] = "  Exercise  "
    data["timezone"] = " UTC "
    data["reminder_times"] = [
        time(18, 0),
        time(7, 0),
        time(7, 0),
    ]

    item = HabitDashboardItemRead(**data)

    assert item.title == "Exercise"
    assert item.timezone == "UTC"
    assert item.reminder_times == [time(7, 0), time(18, 0)]


def test_dashboard_item_rejects_unknown_timezone() -> None:
    data = valid_item_data()
    data["timezone"] = "Mars/Olympus"

    with pytest.raises(
        ValidationError,
        match="Unknown habit dashboard timezone",
    ):
        HabitDashboardItemRead(**data)


def test_dashboard_item_rejects_timezone_aware_reminder_time() -> None:
    data = valid_item_data()
    data["reminder_times"] = [time(7, 0, tzinfo=UTC)]

    with pytest.raises(
        ValidationError,
        match="must not include timezone offsets",
    ):
        HabitDashboardItemRead(**data)


def test_dashboard_item_rejects_invalid_period_range() -> None:
    data = valid_item_data()
    data["period_start"] = date(2026, 6, 25)
    data["period_end"] = date(2026, 6, 24)

    with pytest.raises(
        ValidationError,
        match="period_end cannot be earlier",
    ):
        HabitDashboardItemRead(**data)


def test_dashboard_item_rejects_incorrect_progress_percentage() -> None:
    data = valid_item_data()
    data["progress_percentage"] = 75

    with pytest.raises(
        ValidationError,
        match="does not match its completion count",
    ):
        HabitDashboardItemRead(**data)


def test_completed_dashboard_item_must_meet_target() -> None:
    data = valid_item_data()
    data["status"] = "completed"
    data["progress_percentage"] = 25

    with pytest.raises(
        ValidationError,
        match="must meet their target count",
    ):
        HabitDashboardItemRead(**data)


def test_completed_dashboard_item_accepts_optional_completion_id() -> None:
    data = valid_item_data()
    data.update(
        {
            "completion_id": 15,
            "status": "completed",
            "completion_count": 4,
            "progress_percentage": 100,
        }
    )

    item = HabitDashboardItemRead(**data)

    assert item.completion_id == 15
    assert item.status == "completed"


def test_dashboard_accepts_valid_summary() -> None:
    dashboard = HabitDashboardRead(**valid_dashboard_data())

    assert dashboard.active_habits == 2
    assert dashboard.due_on_date == 1
    assert dashboard.pending_due == 1
    assert len(dashboard.items) == 1


def test_dashboard_rejects_naive_generated_at() -> None:
    data = valid_dashboard_data()
    data["generated_at"] = datetime(2026, 6, 24, 10, 0)

    with pytest.raises(
        ValidationError,
        match="must be timezone-aware",
    ):
        HabitDashboardRead(**data)


def test_dashboard_status_counts_must_equal_due_count() -> None:
    data = valid_dashboard_data()
    data["completed_due"] = 1

    with pytest.raises(
        ValidationError,
        match="status counts must equal due_on_date",
    ):
        HabitDashboardRead(**data)


def test_dashboard_due_count_must_equal_item_count() -> None:
    data = valid_dashboard_data()
    data["due_on_date"] = 2
    data["pending_due"] = 2

    with pytest.raises(
        ValidationError,
        match="must equal the number of items",
    ):
        HabitDashboardRead(**data)


def test_dashboard_due_count_cannot_exceed_active_habits() -> None:
    data = valid_dashboard_data()
    data["active_habits"] = 0

    with pytest.raises(
        ValidationError,
        match="cannot exceed active_habits",
    ):
        HabitDashboardRead(**data)


def test_dashboard_rejects_duplicate_habits() -> None:
    data = valid_dashboard_data()
    data["items"] = [valid_item_data(), valid_item_data()]
    data["due_on_date"] = 2
    data["pending_due"] = 2
    data["active_habits"] = 2

    with pytest.raises(
        ValidationError,
        match="cannot contain duplicate habits",
    ):
        HabitDashboardRead(**data)


def test_dashboard_best_streak_covers_included_items() -> None:
    data = valid_dashboard_data()
    data["best_current_streak"] = 2

    with pytest.raises(
        ValidationError,
        match="cannot be lower than an included habit streak",
    ):
        HabitDashboardRead(**data)