from datetime import UTC, datetime

import pytest

from backend.app.services.discovery import (
    DiscoveryJSONError,
    DiscoveryService,
    DiscoveryValidationError,
)
from backend.app.services.llm.provider import LLMResponse


class FailingLLMProvider:
    def chat(self, request):
        raise AssertionError("LLM should not be called.")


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


def test_discovery_detects_create_habit_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Create a habit named Drink Water every day.",
        current_datetime=datetime(2026, 6, 26, tzinfo=UTC),
    )

    assert result.primary_intent == "create_habit"
    assert result.memory_type == "habit"
    assert result.action_type == "create_habit"
    assert result.requires_action is True
    assert result.should_store is True


def test_discovery_detects_greeting_with_name_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Good morning Memora",
        current_datetime=datetime(2026, 6, 26, tzinfo=UTC),
    )

    assert result.primary_intent == "greeting"
    assert result.should_store is False


def test_discovery_detects_task_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Buy groceries tomorrow",
        current_datetime=datetime(2026, 6, 26, tzinfo=UTC),
    )

    assert result.primary_intent == "create_task"
    assert result.memory_type == "task"
    assert result.action_type == "create_task"


def test_discovery_detects_remember_to_with_time_as_reminder() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Remember to pay rent tomorrow",
        current_datetime=datetime(2026, 6, 26, tzinfo=UTC),
    )

    assert result.primary_intent == "create_reminder"
    assert result.memory_type == "reminder"
    assert result.action_type == "create_reminder"


def test_discovery_detects_daily_briefing_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Give me my daily briefing",
        current_datetime=datetime(2026, 6, 26, tzinfo=UTC),
    )

    assert result.primary_intent == "daily_briefing"
    assert result.requires_retrieval is True
    assert "tasks" in result.retrieval_targets


def test_discovery_detects_create_birthday_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Remember Anika's birthday is July 12.",
        current_datetime=datetime(2026, 7, 3, tzinfo=UTC),
    )

    assert result.primary_intent == "create_birthday"
    assert result.memory_type == "birthday"
    assert result.action_type == "create_birthday"
    assert result.requires_action is True
    assert result.should_store is True


def test_discovery_detects_document_upload_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Save this Aadhaar document and send it whenever I ask.",
        current_datetime=datetime(2026, 7, 5, tzinfo=UTC),
    )

    assert result.primary_intent == "document_upload"
    assert result.memory_type == "document"
    assert result.action_type == "save_document"
    assert result.requires_action is True
    assert result.should_store is True


def test_discovery_detects_document_question_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Send me Rahul Aadhaar pdf.",
        current_datetime=datetime(2026, 7, 5, tzinfo=UTC),
    )

    assert result.primary_intent == "document_question"
    assert result.action_type == "search_documents"
    assert result.requires_retrieval is True
    assert "documents" in result.retrieval_targets
    assert result.should_store is False


def test_discovery_detects_document_list_question_without_llm() -> None:
    service = DiscoveryService(llm_provider=FailingLLMProvider())

    result = service.discover(
        user_message="Send me the list of docs I uploaded this month.",
        current_datetime=datetime(2026, 7, 5, tzinfo=UTC),
    )

    assert result.primary_intent == "document_question"
    assert result.action_type == "search_documents"
    assert result.requires_retrieval is True
    assert "documents" in result.retrieval_targets


def test_discovery_service_uses_llm_for_unclear_message() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "primary_intent": "save_memory",
          "secondary_intents": [],
          "memory_candidate": true,
          "memory_type": "general_memory",
          "importance_score": 5,
          "requires_retrieval": false,
          "retrieval_targets": [],
          "requires_llm_response": true,
          "requires_action": false,
          "action_type": "create_memory",
          "entities": ["blue notebook", "old lamp"],
          "keywords": ["notebook", "lamp"],
          "sensitive_data_detected": false,
          "sensitive_data_types": [],
          "should_store": true,
          "reasoning": "User shared a personal note worth remembering."
        }
        """
    )

    service = DiscoveryService(llm_provider=fake_provider)

    result = service.discover(
        user_message="The blue notebook belongs beside the old lamp.",
        current_datetime=datetime(2026, 5, 31, 10, 0, 0),
    )

    assert result.primary_intent == "save_memory"
    assert result.memory_type == "general_memory"
    assert result.action_type == "create_memory"
    assert result.should_store is True
    assert result.entities == ["blue notebook", "old lamp"]


def test_discovery_service_sends_rendered_prompt_to_llm_for_unclear_message() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "primary_intent": "general_question",
          "secondary_intents": [],
          "memory_candidate": false,
          "memory_type": null,
          "importance_score": 0,
          "requires_retrieval": false,
          "retrieval_targets": [],
          "requires_llm_response": true,
          "requires_action": false,
          "action_type": "answer_question",
          "entities": [],
          "keywords": [],
          "sensitive_data_detected": false,
          "sensitive_data_types": [],
          "should_store": false,
          "reasoning": "Unclear message needs LLM classification."
        }
        """
    )

    service = DiscoveryService(llm_provider=fake_provider)

    service.discover(
        user_message="Explain the cobalt lamp note.",
        current_datetime=datetime(2026, 5, 31, 10, 0, 0),
    )

    sent_message = fake_provider.last_request.messages[0]

    assert sent_message.role == "system"
    assert "Explain the cobalt lamp note." in sent_message.content
    assert "2026-05-31T10:00:00" in sent_message.content
    assert "{user_message}" not in sent_message.content
    assert "{current_datetime}" not in sent_message.content


def test_discovery_service_rejects_invalid_json_from_llm_fallback() -> None:
    fake_provider = FakeLLMProvider(content="not json")
    service = DiscoveryService(llm_provider=fake_provider)

    with pytest.raises(DiscoveryJSONError, match="LLM returned invalid JSON"):
        service.discover(
            user_message="Classify the cobalt lamp note.",
            current_datetime=datetime(2026, 5, 31, 10, 0, 0),
        )


def test_discovery_service_rejects_invalid_discovery_data_from_llm_fallback() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "primary_intent": "not_a_real_intent"
        }
        """
    )
    service = DiscoveryService(llm_provider=fake_provider)

    with pytest.raises(
        DiscoveryValidationError,
        match="LLM returned invalid discovery data",
    ):
        service.discover(
            user_message="Classify the cobalt lamp note.",
            current_datetime=datetime(2026, 5, 31, 10, 0, 0),
        )


def test_discovery_service_recovers_from_incomplete_json() -> None:
    provider = SequenceLLMProvider(
        [
            '{"primary_intent":"general_question"',
            """
            {
              "primary_intent": "general_question",
              "secondary_intents": [],
              "memory_candidate": false,
              "memory_type": null,
              "importance_score": 0,
              "requires_retrieval": false,
              "retrieval_targets": [],
              "requires_llm_response": true,
              "requires_action": false,
              "action_type": "answer_question",
              "entities": [],
              "keywords": [],
              "sensitive_data_detected": false,
              "sensitive_data_types": [],
              "should_store": false,
              "reasoning": "Message requires a generated answer."
            }
            """,
        ]
    )
    service = DiscoveryService(llm_provider=provider)

    result = service.discover(
        user_message="Explain the cobalt lamp note.",
        current_datetime=datetime(2026, 5, 31, 10, 0, 0),
    )

    assert result.primary_intent == "general_question"
    assert len(provider.requests) == 2
    assert "previous response could not be accepted" in (
        provider.requests[1].messages[-1].content
    )
