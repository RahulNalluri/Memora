import pytest
from pydantic import ValidationError

from backend.app.schemas.discovery import DiscoveryResult


def test_greeting_is_never_stored() -> None:
    result = DiscoveryResult(
        primary_intent="greeting",
        memory_candidate=True,
        memory_type="conversation",
        importance_score=8,
        should_store=True,
        reasoning="Greeting only.",
    )

    assert result.memory_candidate is False
    assert result.memory_type is None
    assert result.importance_score == 0
    assert result.should_store is False


def test_low_importance_memory_is_not_stored() -> None:
    result = DiscoveryResult(
        primary_intent="save_memory",
        memory_candidate=True,
        memory_type="general_memory",
        importance_score=3,
        should_store=True,
        reasoning="Low value casual information.",
    )

    assert result.should_store is False


def test_sensitive_data_is_not_stored() -> None:
    result = DiscoveryResult(
        primary_intent="save_memory",
        memory_candidate=True,
        memory_type="general_memory",
        importance_score=9,
        sensitive_data_detected=True,
        sensitive_data_types=["api_key"],
        should_store=True,
        reasoning="Contains unsafe sensitive data.",
    )

    assert result.should_store is False


def test_should_store_requires_memory_type() -> None:
    with pytest.raises(ValidationError):
        DiscoveryResult(
            primary_intent="save_memory",
            memory_candidate=True,
            importance_score=6,
            should_store=True,
            reasoning="Useful personal fact.",
        )


def test_create_task_gets_default_action() -> None:
    result = DiscoveryResult(
        primary_intent="create_task",
        memory_candidate=True,
        memory_type="task",
        importance_score=8,
        should_store=True,
        entities=["assignment", "tomorrow"],
        keywords=["assignment", "task"],
        reasoning="User wants to create a task.",
    )

    assert result.requires_action is True
    assert result.action_type == "create_task"
    assert result.should_store is True


def test_create_watchlist_item_gets_default_action() -> None:
    result = DiscoveryResult(
        primary_intent="create_watchlist_item",
        memory_candidate=True,
        memory_type="watchlist",
        importance_score=5,
        should_store=True,
        entities=["Interstellar"],
        keywords=["movie", "interstellar", "watch"],
        reasoning="User wants to add a movie to watchlist.",
    )

    assert result.requires_action is True
    assert result.action_type == "create_watchlist_item"
    assert result.should_store is True


def test_create_reminder_gets_default_action() -> None:
    result = DiscoveryResult(
        primary_intent="create_reminder",
        memory_candidate=True,
        memory_type="reminder",
        importance_score=8,
        should_store=True,
        entities=["Fight Club", "tomorrow evening"],
        keywords=["reminder", "fight club"],
        reasoning="User wants to create a reminder.",
    )

    assert result.requires_action is True
    assert result.action_type == "create_reminder"
    assert result.should_store is True


def test_discovery_entities_accept_llm_object_format() -> None:
    result = DiscoveryResult(
        primary_intent="create_reminder",
        memory_candidate=True,
        memory_type="reminder",
        importance_score=8,
        should_store=True,
        entities=[
            {"entity_type": "movie", "value": "Fight Club"},
            {"entity_type": "time", "value": "tomorrow evening"},
        ],
        keywords=["reminder", "fight club"],
        reasoning="User wants to create a reminder.",
    )

    assert result.entities == ["Fight Club", "tomorrow evening"]
    assert result.requires_action is True
    assert result.action_type == "create_reminder"


def test_empty_entities_and_keywords_are_removed() -> None:
    result = DiscoveryResult(
        primary_intent="save_memory",
        memory_candidate=True,
        memory_type="preference",
        importance_score=5,
        should_store=True,
        entities=[" Python ", "", "Python"],
        keywords=[" python ", "", "python", "learning"],
        reasoning="User shared a useful preference.",
    )

    assert result.entities == ["Python"]
    assert result.keywords == ["python", "learning"]


def test_ask_memory_requires_retrieval() -> None:
    result = DiscoveryResult(
        primary_intent="ask_memory",
        action_type="search_memory",
        reasoning="User is asking about stored personal information.",
    )

    assert result.requires_action is True
    assert result.requires_retrieval is True
    assert result.retrieval_targets == ["memories"]


def test_daily_briefing_gets_required_retrieval_targets() -> None:
    result = DiscoveryResult(
        primary_intent="daily_briefing",
        reasoning="User requested a daily briefing.",
    )

    assert result.requires_action is True
    assert result.action_type == "generate_daily_briefing"
    assert result.requires_retrieval is True
    assert set(result.retrieval_targets) == {
        "tasks",
        "reminders",
        "habits",
        "birthdays",
        "emails",
    }


def test_duplicate_keywords_are_removed() -> None:
    result = DiscoveryResult(
        primary_intent="save_memory",
        memory_candidate=True,
        memory_type="preference",
        importance_score=5,
        should_store=True,
        keywords=["python", "python", "learning"],
        reasoning="User shared a useful preference.",
    )

    assert result.keywords == ["python", "learning"]