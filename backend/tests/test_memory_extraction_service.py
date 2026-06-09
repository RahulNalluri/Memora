from datetime import datetime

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