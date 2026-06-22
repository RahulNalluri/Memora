from datetime import date, datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.habit_completion import (
    HabitCompletionCreateRequest,
    HabitCompletionListQuery,
    HabitCompletionRead,
    HabitCompletionUpdateRequest,
)


def completion_data() -> dict:
    return {
        "id": 1,
        "habit_id": 2,
        "user_id": 1,
        "period_start": date(2026, 6, 22),
        "period_end": date(2026, 6, 28),
        "status": "completed",
        "completion_count": 3,
        "target_count_snapshot": 3,
        "completed_at": datetime(2026, 6, 27, 18, 0),
        "created_at": datetime(2026, 6, 22, 8, 0),
        "updated_at": datetime(2026, 6, 27, 18, 0),
    }


def test_create_request_accepts_local_period_date() -> None:
    request = HabitCompletionCreateRequest(
        period_date=date(2026, 6, 22),
        initial_count=1,
        note="  Morning exercise  ",
    )

    assert request.period_date == date(2026, 6, 22)
    assert request.initial_count == 1
    assert request.note == "Morning exercise"


def test_create_request_defaults_to_current_period() -> None:
    request = HabitCompletionCreateRequest()

    assert request.period_date is None
    assert request.initial_count == 0


def test_create_request_rejects_negative_count() -> None:
    with pytest.raises(ValidationError):
        HabitCompletionCreateRequest(initial_count=-1)


def test_increment_action_defaults_amount_to_one() -> None:
    request = HabitCompletionUpdateRequest(action="INCREMENT")

    assert request.action == "increment"
    assert request.amount == 1


def test_decrement_action_accepts_amount() -> None:
    request = HabitCompletionUpdateRequest(
        action="decrement",
        amount=2,
    )

    assert request.action == "decrement"
    assert request.amount == 2


def test_complete_action_rejects_amount() -> None:
    with pytest.raises(
        ValidationError,
        match="amount is only allowed",
    ):
        HabitCompletionUpdateRequest(
            action="complete",
            amount=1,
        )


def test_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        HabitCompletionUpdateRequest(action="delete")


def test_completion_read_accepts_completed_record() -> None:
    completion = HabitCompletionRead(**completion_data())

    assert completion.status == "completed"
    assert completion.completion_count == 3
    assert completion.completed_at is not None


def test_completed_record_requires_completed_at() -> None:
    data = completion_data()
    data["completed_at"] = None

    with pytest.raises(
        ValidationError,
        match="require completed_at",
    ):
        HabitCompletionRead(**data)


def test_completed_record_must_meet_target() -> None:
    data = completion_data()
    data["completion_count"] = 2

    with pytest.raises(
        ValidationError,
        match="must meet their target count",
    ):
        HabitCompletionRead(**data)


def test_pending_record_rejects_completed_at() -> None:
    data = completion_data()
    data["status"] = "pending"

    with pytest.raises(
        ValidationError,
        match="Only completed habit records",
    ):
        HabitCompletionRead(**data)


def test_missed_record_requires_missed_at() -> None:
    data = completion_data()
    data["status"] = "missed"
    data["completion_count"] = 1
    data["completed_at"] = None
    data["missed_at"] = None

    with pytest.raises(
        ValidationError,
        match="require missed_at",
    ):
        HabitCompletionRead(**data)


def test_completion_read_rejects_invalid_period() -> None:
    data = completion_data()
    data["period_start"] = date(2026, 6, 29)
    data["period_end"] = date(2026, 6, 22)

    with pytest.raises(
        ValidationError,
        match="period_end cannot be earlier",
    ):
        HabitCompletionRead(**data)


def test_completion_list_query_normalizes_status() -> None:
    query = HabitCompletionListQuery(
        status="COMPLETED",
        period_after=date(2026, 6, 1),
        period_before=date(2026, 6, 30),
        limit=25,
    )

    assert query.status == "completed"
    assert query.limit == 25


def test_completion_list_query_rejects_invalid_range() -> None:
    with pytest.raises(
        ValidationError,
        match="period_after cannot be later",
    ):
        HabitCompletionListQuery(
            period_after=date(2026, 6, 30),
            period_before=date(2026, 6, 1),
        )