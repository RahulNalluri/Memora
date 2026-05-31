from datetime import datetime

import pytest

from backend.app.services.discovery import (
    DiscoveryJSONError,
    DiscoveryService,
    DiscoveryValidationError,
)
from backend.app.services.llm.provider import LLMResponse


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


def test_discovery_service_returns_valid_discovery_result() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "primary_intent": "create_watchlist_item",
          "secondary_intents": [],
          "memory_candidate": true,
          "memory_type": "watchlist",
          "importance_score": 5,
          "requires_retrieval": false,
          "retrieval_targets": [],
          "requires_llm_response": true,
          "requires_action": true,
          "action_type": "create_watchlist_item",
          "entities": ["Interstellar", "this weekend"],
          "keywords": ["movie", "interstellar", "watch"],
          "sensitive_data_detected": false,
          "sensitive_data_types": [],
          "should_store": true,
          "reasoning": "User wants to add a movie to watchlist."
        }
        """
    )

    service = DiscoveryService(llm_provider=fake_provider)

    result = service.discover(
        user_message="I want to watch Interstellar this weekend.",
        current_datetime=datetime(2026, 5, 31, 10, 0, 0),
    )

    assert result.primary_intent == "create_watchlist_item"
    assert result.memory_type == "watchlist"
    assert result.action_type == "create_watchlist_item"
    assert result.should_store is True
    assert result.entities == ["Interstellar", "this weekend"]


def test_discovery_service_sends_rendered_prompt_to_llm() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "primary_intent": "greeting",
          "secondary_intents": [],
          "memory_candidate": false,
          "memory_type": null,
          "importance_score": 0,
          "requires_retrieval": false,
          "retrieval_targets": [],
          "requires_llm_response": true,
          "requires_action": false,
          "action_type": null,
          "entities": [],
          "keywords": [],
          "sensitive_data_detected": false,
          "sensitive_data_types": [],
          "should_store": false,
          "reasoning": "Greeting only."
        }
        """
    )

    service = DiscoveryService(llm_provider=fake_provider)

    service.discover(
        user_message="Hello",
        current_datetime=datetime(2026, 5, 31, 10, 0, 0),
    )

    sent_message = fake_provider.last_request.messages[0]

    assert sent_message.role == "system"
    assert "Hello" in sent_message.content
    assert "2026-05-31T10:00:00" in sent_message.content
    assert "{user_message}" not in sent_message.content
    assert "{current_datetime}" not in sent_message.content


def test_discovery_service_rejects_invalid_json() -> None:
    fake_provider = FakeLLMProvider(content="not json")
    service = DiscoveryService(llm_provider=fake_provider)

    with pytest.raises(DiscoveryJSONError, match="LLM returned invalid JSON"):
        service.discover(
            user_message="Hello",
            current_datetime=datetime(2026, 5, 31, 10, 0, 0),
        )


def test_discovery_service_rejects_invalid_discovery_data() -> None:
    fake_provider = FakeLLMProvider(
        content="""
        {
          "primary_intent": "not_a_real_intent"
        }
        """
    )
    service = DiscoveryService(llm_provider=fake_provider)

    with pytest.raises(DiscoveryValidationError, match="LLM returned invalid discovery data"):
        service.discover(
            user_message="Hello",
            current_datetime=datetime(2026, 5, 31, 10, 0, 0),
        )