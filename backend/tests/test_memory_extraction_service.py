from datetime import UTC, datetime

import pytest

from backend.app.schemas.discovery import DiscoveryResult
from backend.app.services.llm.provider import LLMResponse
from backend.app.services.memory_extraction import (
    MemoryExtractionJSONError,
    MemoryExtractionService,
    MemoryExtractionValidationError,
)


class FakeLLMProvider:
    def __init__(self, content: str) -> None:
        self.content = content
        self.last_request = None

    def chat(self, request):
        self.last_request = request

        return LLMResponse(
            content=self.content,
            model="fake-model",
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
        )


class SequenceLLMProvider:
    def __init__(self, contents: list[str]) -> None:
        self.contents = list(contents)
        self.requests = []

    def chat(self, request):
        self.requests.append(request)
        return LLMResponse(
            content=self.contents.pop(0),
            model="fake-model",
        )


def make_watchlist_discovery_result() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_watchlist_item",
        memory_candidate=True,
        memory_type="watchlist",
        importance_score=5,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_watchlist_item",
        entities=["Interstellar", "this weekend"],
        keywords=["movie", "interstellar", "watch"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to add a movie to watchlist.",
    )


def test_memory_extraction_service_returns_valid_result() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "raw_input": "I want to watch Interstellar this weekend.",
          "summary": "User wants to watch Interstellar this weekend.",
          "intent": "create_watchlist_item",
          "memory_type": "watchlist",
          "importance_score": 5,
          "confidence_score": 0.95,
          "entities": [
            {
              "text": "Interstellar",
              "type": "movie",
              "normalized_value": "interstellar"
            },
            {
              "text": "this weekend",
              "type": "date",
              "normalized_value": null
            }
          ],
          "keywords": ["movie", "interstellar", "watch"],
          "metadata": {
            "item_type": "movie",
            "planned_for": "this weekend"
          }
        }
        """
    )

    service = MemoryExtractionService(llm_provider=fake_provider)

    result = service.extract(
        user_message="I want to watch Interstellar this weekend.",
        discovery_result=make_watchlist_discovery_result(),
        current_datetime=datetime(2026, 6, 9, 10, 0, 0),
    )

    assert result.raw_input == "I want to watch Interstellar this weekend."
    assert result.summary == "User wants to watch Interstellar this weekend."
    assert result.intent == "create_watchlist_item"
    assert result.memory_type == "watchlist"
    assert result.importance_score == 5
    assert result.confidence_score == 0.95
    assert result.keywords == ["movie", "interstellar", "watch"]
    assert result.metadata["item_type"] == "movie"


def test_memory_extraction_service_sends_rendered_prompt_to_llm() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "raw_input": "I want to watch Interstellar this weekend.",
          "summary": "User wants to watch Interstellar this weekend.",
          "intent": "create_watchlist_item",
          "memory_type": "watchlist",
          "importance_score": 5,
          "confidence_score": 0.95,
          "entities": [],
          "keywords": ["movie", "interstellar", "watch"],
          "metadata": {}
        }
        """
    )

    service = MemoryExtractionService(llm_provider=fake_provider)

    service.extract(
        user_message="I want to watch Interstellar this weekend.",
        discovery_result=make_watchlist_discovery_result(),
        current_datetime=datetime(2026, 6, 9, 10, 0, 0),
    )

    sent_message = fake_provider.last_request.messages[0]

    assert sent_message.role == "system"
    assert "I want to watch Interstellar this weekend." in sent_message.content
    assert "create_watchlist_item" in sent_message.content
    assert "2026-06-09T10:00:00" in sent_message.content
    assert "{user_message}" not in sent_message.content
    assert "{discovery_result}" not in sent_message.content
    assert "{current_datetime}" not in sent_message.content


def test_memory_extraction_service_rejects_invalid_json() -> None:
    fake_provider = FakeLLMProvider(content="not json")
    service = MemoryExtractionService(llm_provider=fake_provider)

    with pytest.raises(
        MemoryExtractionJSONError,
        match="LLM returned invalid memory extraction JSON",
    ):
        service.extract(
            user_message="I want to watch Interstellar this weekend.",
            discovery_result=make_watchlist_discovery_result(),
            current_datetime=datetime(2026, 6, 9, 10, 0, 0),
        )


def test_memory_extraction_recovers_from_invalid_schema_data() -> None:
    provider = SequenceLLMProvider(
        [
            """
            {
              "raw_input": "I want to watch Interstellar this weekend.",
              "summary": "Watch Interstellar.",
              "intent": "create_watchlist_item",
              "memory_type": "not_real",
              "importance_score": 5,
              "confidence_score": 0.95,
              "entities": [],
              "keywords": ["interstellar"],
              "metadata": {}
            }
            """,
            """
            {
              "raw_input": "I want to watch Interstellar this weekend.",
              "summary": "User wants to watch Interstellar this weekend.",
              "intent": "create_watchlist_item",
              "memory_type": "watchlist",
              "importance_score": 5,
              "confidence_score": 0.95,
              "entities": [],
              "keywords": ["movie", "interstellar", "watch"],
              "metadata": {"item_type": "movie"}
            }
            """,
        ]
    )
    service = MemoryExtractionService(llm_provider=provider)

    result = service.extract(
        user_message="I want to watch Interstellar this weekend.",
        discovery_result=make_watchlist_discovery_result(),
        current_datetime=datetime(2026, 6, 9, 10, 0, 0),
    )

    assert result.memory_type == "watchlist"
    assert result.metadata["item_type"] == "movie"
    assert len(provider.requests) == 2


def test_memory_extraction_service_rejects_invalid_schema_data() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "raw_input": "I want to watch Interstellar this weekend.",
          "summary": "User wants to watch Interstellar this weekend.",
          "intent": "create_watchlist_item",
          "memory_type": "not_real",
          "importance_score": 5,
          "confidence_score": 0.95,
          "entities": [],
          "keywords": ["movie"],
          "metadata": {}
        }
        """
    )
    service = MemoryExtractionService(llm_provider=fake_provider)

    with pytest.raises(
        MemoryExtractionValidationError,
        match="LLM returned invalid memory extraction data",
    ):
        service.extract(
            user_message="I want to watch Interstellar this weekend.",
            discovery_result=make_watchlist_discovery_result(),
            current_datetime=datetime(2026, 6, 9, 10, 0, 0),
        )
        
def make_habit_discovery_result() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_habit",
        memory_candidate=True,
        memory_type="habit",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_habit",
        entities=[],
        keywords=["habit"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to create a habit.",
    )


def make_birthday_discovery_result() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_birthday",
        memory_candidate=True,
        memory_type="birthday",
        importance_score=9,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_birthday",
        entities=["Anika", "July 12"],
        keywords=["birthday"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to save a birthday.",
    )


def make_document_upload_discovery_result() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="document_upload",
        memory_candidate=True,
        memory_type="document",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="save_document",
        entities=["Rahul Aadhaar Card"],
        keywords=["document", "aadhaar"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to save a document.",
    )


def make_task_discovery_result() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_task",
        memory_candidate=True,
        memory_type="task",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_task",
        entities=["project", "20th July"],
        keywords=["task", "project"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to create a task.",
    )


def make_reminder_discovery_result() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_reminder",
        memory_candidate=True,
        memory_type="reminder",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_reminder",
        entities=["FIFA finals", "tomorrow"],
        keywords=["reminder", "fifa"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to create a reminder.",
    )


def test_memory_extraction_deterministically_extracts_task_and_due_date() -> None:
    provider = FakeLLMProvider(content="")
    service = MemoryExtractionService(llm_provider=provider)

    result = service.extract(
        user_message=(
            "create a task to complete the project by 20th july this month"
        ),
        discovery_result=make_task_discovery_result(),
        current_datetime=datetime(2026, 7, 18, 10, 0, 0),
    )

    assert provider.last_request is None
    assert result.memory_type == "task"
    assert result.intent == "create_task"
    assert result.metadata["title"] == "Complete the project"
    assert result.metadata["due_text"] == "20th july"
    assert result.metadata["due_date"] == "2026-07-20T23:59:00"
    assert result.metadata["priority_hint"] == "medium"
    assert result.keywords == ["task", "complete", "project"]


def test_memory_extraction_asks_for_time_when_only_date_is_present() -> None:
    provider = FakeLLMProvider(content="")
    service = MemoryExtractionService(llm_provider=provider)

    result = service.extract(
        user_message="remind me to watch fifa finals tomorrow",
        discovery_result=make_reminder_discovery_result(),
        current_datetime=datetime(2026, 7, 18, 10, 0, 0),
    )

    assert provider.last_request is None
    assert result.metadata["title"] == "Watch fifa finals"
    assert result.metadata["missing_fields"] == ["time"]
    assert result.metadata["clarification_question"] == (
        "What time tomorrow should I remind you?"
    )
    assert "due_at" not in result.metadata


def test_memory_extraction_resolves_tomorrow_in_user_timezone() -> None:
    service = MemoryExtractionService(
        llm_provider=FakeLLMProvider(content=""),
        default_timezone="Asia/Kolkata",
    )

    result = service.extract(
        user_message="remind me to watch fifa finals tomorrow at 8 pm",
        discovery_result=make_reminder_discovery_result(),
        current_datetime=datetime(2026, 7, 18, 20, 0, tzinfo=UTC),
    )

    assert result.metadata["due_at"] == "2026-07-20T20:00:00+05:30"


def test_memory_extraction_preserves_explicit_reminder_time() -> None:
    service = MemoryExtractionService(
        llm_provider=FakeLLMProvider(content=""),
        default_timezone="Asia/Kolkata",
    )

    result = service.extract(
        user_message="remind to watch fifa at tomorrow at 11 pm",
        discovery_result=make_reminder_discovery_result(),
        current_datetime=datetime(2026, 7, 18, 10, 0, tzinfo=UTC),
    )

    assert result.metadata["title"] == "Watch fifa"
    assert result.metadata["due_at"] == "2026-07-19T23:00:00+05:30"


def test_memory_extraction_requests_date_for_unscheduled_reminder() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="remind me to watch fifa finals",
        discovery_result=make_reminder_discovery_result(),
        current_datetime=datetime(2026, 7, 18, 10, 0, 0),
    )

    assert result.metadata["title"] == "Watch fifa finals"
    assert result.metadata["clarification_question"] == (
        "What date and time should I remind you?"
    )
    assert result.metadata["missing_fields"] == ["date", "time"]
    assert "due_at" not in result.metadata


def test_memory_extraction_asks_for_date_when_only_time_is_present() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="remind me to watch fifa finals at 8 pm",
        discovery_result=make_reminder_discovery_result(),
        current_datetime=datetime(2026, 7, 18, 10, 0, 0),
    )

    assert result.metadata["title"] == "Watch fifa finals"
    assert result.metadata["missing_fields"] == ["date"]
    assert result.metadata["clarification_question"] == (
        "Which day should I schedule that for?"
    )
    assert "due_at" not in result.metadata


def test_memory_extraction_deterministically_extracts_birthday() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message=(
            "Remember Anika's birthday is July 12, 2002. "
            "She is my friend. Remind me 7 days before at 9 AM "
            "Asia/Kolkata."
        ),
        discovery_result=make_birthday_discovery_result(),
        current_datetime=datetime(2026, 7, 3, 10, 0, 0),
    )

    assert result.memory_type == "birthday"
    assert result.intent == "create_birthday"
    assert result.metadata["birthday_creation_ready"] is True
    assert result.metadata["name"] == "Anika"
    assert result.metadata["birth_month"] == 7
    assert result.metadata["birth_day"] == 12
    assert result.metadata["birth_year"] == 2002
    assert result.metadata["relationship"] == "friend"
    assert result.metadata["timezone"] == "Asia/Kolkata"
    assert result.metadata["reminder_days_before"] == [7]
    assert result.metadata["reminder_time"] == "09:00:00"
    assert "birthday" in result.keywords


def test_memory_extraction_deterministically_extracts_document_upload() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="Save this document as Rahul Aadhaar Card.",
        discovery_result=make_document_upload_discovery_result(),
        current_datetime=datetime(2026, 7, 5, 10, 0, 0),
    )

    assert result.memory_type == "document"
    assert result.intent == "document_upload"
    assert result.metadata["title"] == "Rahul Aadhaar Card"
    assert result.metadata["document_type"] == "identity"
    assert result.metadata["sensitivity"] == "restricted"
    assert "document" in result.keywords
    assert "aadhaar" in result.keywords


def test_memory_extraction_deterministically_extracts_natural_daily_habit() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="Read for 20 minutes daily at 19:00.",
        discovery_result=make_habit_discovery_result(),
        current_datetime=datetime(2026, 6, 26, 10, 0, 0),
    )

    assert result.memory_type == "habit"
    assert result.metadata["habit_creation_ready"] is True
    assert result.metadata["title"] == "Read for"
    assert result.metadata["frequency"] == "daily"
    assert result.metadata["target_count"] == 20
    assert result.metadata["target_unit"] == "minutes"
    assert result.metadata["reminder_times"] == ["19:00:00"]


def test_memory_extraction_deterministically_extracts_weekdays() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="Go to gym every weekdays at 07:30.",
        discovery_result=make_habit_discovery_result(),
        current_datetime=datetime(2026, 6, 26, 10, 0, 0),
    )

    assert result.metadata["title"] == "gym"
    assert result.metadata["frequency"] == "weekly"
    assert result.metadata["schedule_mode"] == "fixed"
    assert result.metadata["days_of_week"] == [0, 1, 2, 3, 4]
    assert result.metadata["target_count"] == 5
    assert result.metadata["reminder_times"] == ["07:30:00"]


def test_memory_extraction_deterministically_extracts_target_units() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="Drink water 8 glasses daily.",
        discovery_result=make_habit_discovery_result(),
        current_datetime=datetime(2026, 6, 26, 10, 0, 0),
    )

    assert result.metadata["title"] == "Drink water"
    assert result.metadata["frequency"] == "daily"
    assert result.metadata["target_count"] == 8
    assert result.metadata["target_unit"] == "glasses"


def test_memory_extraction_vague_habit_requests_clarification() -> None:
    service = MemoryExtractionService(llm_provider=FakeLLMProvider(content=""))

    result = service.extract(
        user_message="Create an exercise habit.",
        discovery_result=make_habit_discovery_result(),
        current_datetime=datetime(2026, 6, 26, 10, 0, 0),
    )

    assert result.metadata["habit_creation_ready"] is False
    assert result.metadata["title"] == "exercise"
    assert "How often" in result.metadata["clarification_question"]
