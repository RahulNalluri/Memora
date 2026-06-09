import pytest
from pydantic import ValidationError

from backend.app.schemas.memory_extraction import (
    ExtractedEntity,
    MemoryExtractionResult,
)


def test_valid_watchlist_memory_extraction() -> None:
    result = MemoryExtractionResult(
        raw_input="I want to watch Interstellar this weekend.",
        summary="User wants to watch Interstellar this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        confidence_score=0.95,
        entities=[
            {
                "text": "Interstellar",
                "type": "movie",
                "normalized_value": "interstellar",
            },
            {
                "text": "this weekend",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["Movie", "interstellar", "watch", "movie"],
        metadata={
            "item_type": "movie",
            "planned_for": "this weekend",
        },
    )

    assert result.raw_input == "I want to watch Interstellar this weekend."
    assert result.summary == "User wants to watch Interstellar this weekend."
    assert result.intent == "create_watchlist_item"
    assert result.memory_type == "watchlist"
    assert result.importance_score == 5
    assert result.confidence_score == 0.95
    assert result.keywords == ["movie", "interstellar", "watch"]
    assert result.entities[0].text == "Interstellar"
    assert result.metadata["item_type"] == "movie"


def test_valid_task_memory_extraction() -> None:
    result = MemoryExtractionResult(
        raw_input="I have to submit my assignment tomorrow.",
        summary="User needs to submit an assignment tomorrow.",
        intent="create_task",
        memory_type="task",
        importance_score=8,
        confidence_score=0.9,
        entities=[
            {
                "text": "assignment",
                "type": "task",
                "normalized_value": "assignment",
            },
            {
                "text": "tomorrow",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["assignment", "submit", "task"],
        metadata={
            "due_text": "tomorrow",
            "priority_hint": "medium",
        },
    )

    assert result.memory_type == "task"
    assert result.importance_score == 8
    assert result.metadata["due_text"] == "tomorrow"


def test_entity_strings_are_stripped() -> None:
    entity = ExtractedEntity(
        text="  Interstellar  ",
        type="  movie  ",
        normalized_value="  interstellar  ",
    )

    assert entity.text == "Interstellar"
    assert entity.type == "movie"
    assert entity.normalized_value == "interstellar"


def test_required_strings_are_stripped() -> None:
    result = MemoryExtractionResult(
        raw_input="  I prefer short answers.  ",
        summary="  User prefers short answers.  ",
        intent="  preference_update  ",
        memory_type="preference",
        importance_score=5,
        confidence_score=0.85,
        entities=[],
        keywords=["short", "answers"],
        metadata={},
    )

    assert result.raw_input == "I prefer short answers."
    assert result.summary == "User prefers short answers."
    assert result.intent == "preference_update"


def test_importance_score_must_be_between_zero_and_ten() -> None:
    with pytest.raises(ValidationError):
        MemoryExtractionResult(
            raw_input="I want to watch Interstellar.",
            summary="User wants to watch Interstellar.",
            intent="create_watchlist_item",
            memory_type="watchlist",
            importance_score=11,
            confidence_score=0.9,
            entities=[],
            keywords=["interstellar"],
            metadata={},
        )


def test_confidence_score_must_be_between_zero_and_one() -> None:
    with pytest.raises(ValidationError):
        MemoryExtractionResult(
            raw_input="I want to watch Interstellar.",
            summary="User wants to watch Interstellar.",
            intent="create_watchlist_item",
            memory_type="watchlist",
            importance_score=5,
            confidence_score=1.5,
            entities=[],
            keywords=["interstellar"],
            metadata={},
        )


def test_invalid_memory_type_is_rejected() -> None:
    with pytest.raises(ValidationError):
        MemoryExtractionResult(
            raw_input="I want to watch Interstellar.",
            summary="User wants to watch Interstellar.",
            intent="create_watchlist_item",
            memory_type="invalid_type",
            importance_score=5,
            confidence_score=0.9,
            entities=[],
            keywords=["interstellar"],
            metadata={},
        )


def test_zero_importance_requires_sensitive_data_flag() -> None:
    with pytest.raises(ValidationError):
        MemoryExtractionResult(
            raw_input="hello",
            summary="Greeting only.",
            intent="greeting",
            memory_type="conversation",
            importance_score=0,
            confidence_score=1.0,
            entities=[],
            keywords=[],
            metadata={},
        )


def test_zero_importance_allowed_for_unsafe_sensitive_data() -> None:
    result = MemoryExtractionResult(
        raw_input="My API key is secret.",
        summary="Unsafe sensitive data detected.",
        intent="save_memory",
        memory_type="general_memory",
        importance_score=0,
        confidence_score=1.0,
        entities=[],
        keywords=[],
        metadata={"unsafe_sensitive_data": True},
    )

    assert result.importance_score == 0
    assert result.metadata["unsafe_sensitive_data"] is True