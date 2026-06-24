from datetime import date, time

import pytest

from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.habit_chat_action import (
    DEFAULT_CLARIFICATION_QUESTION,
    HabitChatActionResult,
    HabitChatActionService,
    InvalidHabitChatExtractionError,
    InvalidHabitChatTimezoneError,
)


class FakeHabit:
    def __init__(self, habit_id: int = 25) -> None:
        self.id = habit_id


class FakeHabitService:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create_habit(self, **kwargs):
        self.calls.append(kwargs)
        return FakeHabit()


def make_extraction(
    *,
    metadata: dict,
    memory_type: str = "habit",
) -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Exercise three times every week at 7 AM.",
        summary="User wants to exercise three times every week.",
        intent="create_habit",
        memory_type=memory_type,
        importance_score=7,
        confidence_score=0.95,
        entities=[],
        keywords=["exercise", "habit", "weekly"],
        metadata=metadata,
    )


def valid_metadata() -> dict:
    return {
        "title": "Exercise",
        "description": None,
        "frequency": "weekly",
        "schedule_mode": "flexible",
        "target_count": 3,
        "days_of_week": [],
        "day_of_month": None,
        "monthly_overflow_policy": None,
        "start_date": "2026-06-24",
        "end_date": None,
        "timezone": None,
        "reminder_times": ["07:00:00"],
        "habit_creation_ready": True,
        "clarification_question": None,
    }


def test_create_habit_from_valid_extraction() -> None:
    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
        default_timezone="Asia/Kolkata",
    )

    result = service.create_from_extraction(
        extraction=make_extraction(metadata=valid_metadata()),
        source_message_id=10,
        source_memory_id=20,
        user_id=1,
    )

    assert result.created is True
    assert result.created_habit_id == 25
    assert result.clarification_question is None
    assert len(habit_service.calls) == 1

    call = habit_service.calls[0]

    assert call["title"] == "Exercise"
    assert call["description"] == (
        "User wants to exercise three times every week."
    )
    assert call["frequency"] == "weekly"
    assert call["schedule_mode"] == "flexible"
    assert call["target_count"] == 3
    assert call["start_date"] == date(2026, 6, 24)
    assert call["timezone"] == "Asia/Kolkata"
    assert call["reminder_times"] == [time(7, 0)]
    assert call["source_message_id"] == 10
    assert call["source_memory_id"] == 20
    assert call["user_id"] == 1
    assert call["habit_metadata"]["source"] == "chat"


def test_explicit_timezone_overrides_default() -> None:
    metadata = valid_metadata()
    metadata["timezone"] = "Europe/London"

    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
        default_timezone="Asia/Kolkata",
    )

    service.create_from_extraction(
        extraction=make_extraction(metadata=metadata),
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert habit_service.calls[0]["timezone"] == "Europe/London"


def test_fixed_weekly_metadata_is_validated() -> None:
    metadata = valid_metadata()
    metadata.update(
        {
            "schedule_mode": "fixed",
            "target_count": 3,
            "days_of_week": [0, 2, 4],
        }
    )

    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
        default_timezone="UTC",
    )

    result = service.create_from_extraction(
        extraction=make_extraction(metadata=metadata),
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert result.created is True
    assert habit_service.calls[0]["days_of_week"] == [0, 2, 4]


def test_not_ready_extraction_returns_clarification() -> None:
    metadata = valid_metadata()
    metadata.update(
        {
            "habit_creation_ready": False,
            "clarification_question": (
                "Which days should this habit run?"
            ),
        }
    )

    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
    )

    result = service.create_from_extraction(
        extraction=make_extraction(metadata=metadata),
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert result.created is False
    assert result.created_habit_id is None
    assert result.clarification_question == (
        "Which days should this habit run?"
    )
    assert habit_service.calls == []


def test_missing_readiness_returns_default_clarification() -> None:
    metadata = valid_metadata()
    metadata.pop("habit_creation_ready")

    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
    )

    result = service.create_from_extraction(
        extraction=make_extraction(metadata=metadata),
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert result.clarification_question == (
        DEFAULT_CLARIFICATION_QUESTION
    )
    assert habit_service.calls == []


def test_missing_required_metadata_prevents_creation() -> None:
    metadata = valid_metadata()
    metadata.pop("frequency")

    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
    )

    result = service.create_from_extraction(
        extraction=make_extraction(metadata=metadata),
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert result.created is False
    assert habit_service.calls == []


def test_invalid_schedule_returns_clarification() -> None:
    metadata = valid_metadata()
    metadata.update(
        {
            "schedule_mode": "fixed",
            "days_of_week": [],
        }
    )

    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
    )

    result = service.create_from_extraction(
        extraction=make_extraction(metadata=metadata),
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert result.created is False
    assert result.clarification_question == (
        DEFAULT_CLARIFICATION_QUESTION
    )
    assert habit_service.calls == []


def test_missing_extraction_returns_clarification() -> None:
    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
    )

    result = service.create_from_extraction(
        extraction=None,
        source_message_id=10,
        source_memory_id=None,
        user_id=1,
    )

    assert result.created is False
    assert result.clarification_question == (
        DEFAULT_CLARIFICATION_QUESTION
    )
    assert habit_service.calls == []


def test_non_habit_extraction_is_rejected() -> None:
    habit_service = FakeHabitService()
    service = HabitChatActionService(
        habit_service=habit_service,
    )

    with pytest.raises(
        InvalidHabitChatExtractionError,
        match="requires a habit memory extraction",
    ):
        service.create_from_extraction(
            extraction=make_extraction(
                metadata=valid_metadata(),
                memory_type="task",
            ),
            source_message_id=10,
            source_memory_id=None,
            user_id=1,
        )


def test_invalid_default_timezone_is_rejected() -> None:
    with pytest.raises(
        InvalidHabitChatTimezoneError,
        match="Unknown habit chat default timezone",
    ):
        HabitChatActionService(
            habit_service=FakeHabitService(),
            default_timezone="Invalid/Timezone",
        )


def test_action_result_requires_one_outcome() -> None:
    with pytest.raises(
        ValueError,
        match="either a created habit or a clarification",
    ):
        HabitChatActionResult()

    with pytest.raises(
        ValueError,
        match="either a created habit or a clarification",
    ):
        HabitChatActionResult(
            created_habit_id=1,
            clarification_question="Clarify this.",
        )