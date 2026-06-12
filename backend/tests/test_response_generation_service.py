from datetime import datetime

import pytest

from backend.app.services.llm.provider import LLMResponse
from backend.app.services.response_generation import (
    EmptyAssistantResponseError,
    EmptyUserMessageError,
    ResponseGenerationService,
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
            prompt_tokens=20,
            completion_tokens=8,
            total_tokens=28,
        )


def test_response_generation_returns_assistant_response() -> None:
    fake_provider = FakeLLMProvider(
        content="You wanted to watch Fight Club this weekend."
    )
    service = ResponseGenerationService(llm_provider=fake_provider)

    response = service.generate_response(
        user_message="What movie did I want to watch?",
        retrieved_context=(
            "Relevant memories:\n"
            "1. [watchlist] User wants to watch Fight Club this weekend."
        ),
        current_datetime=datetime(2026, 6, 12, 10, 0, 0),
    )

    assert response == "You wanted to watch Fight Club this weekend."


def test_response_generation_sends_rendered_prompt_to_llm() -> None:
    fake_provider = FakeLLMProvider(
        content="You wanted to watch Fight Club this weekend."
    )
    service = ResponseGenerationService(llm_provider=fake_provider)

    service.generate_response(
        user_message="  What movie did I want to watch?  ",
        retrieved_context=(
            "Relevant memories:\n"
            "1. [watchlist] User wants to watch Fight Club this weekend."
        ),
        current_datetime=datetime(2026, 6, 12, 10, 0, 0),
    )

    sent_message = fake_provider.last_request.messages[0]

    assert sent_message.role == "system"
    assert "What movie did I want to watch?" in sent_message.content
    assert "User wants to watch Fight Club this weekend." in sent_message.content
    assert "2026-06-12T10:00:00" in sent_message.content
    assert "{user_message}" not in sent_message.content
    assert "{retrieved_context}" not in sent_message.content
    assert "{current_datetime}" not in sent_message.content

    assert fake_provider.last_request.temperature == 0.2
    assert fake_provider.last_request.max_tokens == 500


def test_response_generation_uses_empty_context_fallback() -> None:
    fake_provider = FakeLLMProvider(
        content="I could not find that in your memory."
    )
    service = ResponseGenerationService(llm_provider=fake_provider)

    response = service.generate_response(
        user_message="What movie did I want to watch?",
        retrieved_context="   ",
        current_datetime=datetime(2026, 6, 12, 10, 0, 0),
    )

    sent_message = fake_provider.last_request.messages[0]

    assert response == "I could not find that in your memory."
    assert "No relevant memories were found." in sent_message.content


def test_response_generation_rejects_empty_user_message() -> None:
    service = ResponseGenerationService(
        llm_provider=FakeLLMProvider(content="Does not matter.")
    )

    with pytest.raises(EmptyUserMessageError, match="User message cannot be empty"):
        service.generate_response(
            user_message="   ",
            retrieved_context="Relevant memories.",
            current_datetime=datetime(2026, 6, 12, 10, 0, 0),
        )


def test_response_generation_rejects_empty_llm_response() -> None:
    service = ResponseGenerationService(
        llm_provider=FakeLLMProvider(content="   ")
    )

    with pytest.raises(
        EmptyAssistantResponseError,
        match="LLM returned an empty assistant response",
    ):
        service.generate_response(
            user_message="What movie did I want to watch?",
            retrieved_context="Relevant memories.",
            current_datetime=datetime(2026, 6, 12, 10, 0, 0),
        )


def test_response_generation_strips_assistant_response() -> None:
    service = ResponseGenerationService(
        llm_provider=FakeLLMProvider(
            content="  You wanted to watch Fight Club this weekend.  "
        )
    )

    response = service.generate_response(
        user_message="What movie did I want to watch?",
        retrieved_context=(
            "Relevant memories:\n"
            "1. [watchlist] User wants to watch Fight Club this weekend."
        ),
        current_datetime=datetime(2026, 6, 12, 10, 0, 0),
    )

    assert response == "You wanted to watch Fight Club this weekend."