import httpx
import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMProviderResponseError,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


def make_settings() -> Settings:
    return Settings(
        llm_api_key="test-key",
        llm_base_url="https://example.com/v1",
        llm_model="test-model",
        llm_provider="test-provider",
    )

class FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.payload


class FakeHTTPClient:
    def __init__(self) -> None:
        self.last_url: str | None = None
        self.last_headers: dict | None = None
        self.last_json: dict | None = None
        self.closed = False

    def post(self, url: str, headers: dict, json: dict) -> FakeHTTPResponse:
        self.last_url = url
        self.last_headers = headers
        self.last_json = json

        return FakeHTTPResponse(
            {
                "model": "test-model",
                "choices": [
                    {
                        "message": {
                            "content": "{\"primary_intent\":\"greeting\"}"
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                },
            }
        )

    def close(self) -> None:
        self.closed = True


def test_llm_request_requires_valid_temperature() -> None:
    with pytest.raises(ValidationError):
        LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            temperature=3.0,
        )


def test_provider_requires_api_key() -> None:
    settings = Settings(llm_api_key=None)
    provider = OpenAICompatibleLLMProvider(settings=settings, client=FakeHTTPClient())

    with pytest.raises(ValueError, match="LLM API key is not configured"):
        provider.chat(
            LLMRequest(messages=[LLMMessage(role="user", content="Hello")])
        )


def test_provider_sends_openai_compatible_request() -> None:
    settings = Settings(
        llm_api_key="test-key",
        llm_base_url="https://example.com/v1",
        llm_model="test-model",
    )
    fake_client = FakeHTTPClient()
    provider = OpenAICompatibleLLMProvider(settings=settings, client=fake_client)

    response = provider.chat(
        LLMRequest(
            messages=[
                LLMMessage(role="system", content="Classify this message."),
                LLMMessage(role="user", content="Hi"),
            ],
            temperature=0.2,
            max_tokens=100,
        )
    )

    assert fake_client.last_url == "https://example.com/v1/chat/completions"
    assert fake_client.last_headers == {
        "Authorization": "Bearer test-key",
        "Content-Type": "application/json",
    }
    assert fake_client.last_json == {
        "model": "test-model",
        "messages": [
            {"role": "system", "content": "Classify this message."},
            {"role": "user", "content": "Hi"},
        ],
        "temperature": 0.2,
        "max_tokens": 100,
    }

    assert response.content == "{\"primary_intent\":\"greeting\"}"
    assert response.model == "test-model"
    assert response.prompt_tokens == 10
    assert response.completion_tokens == 5
    assert response.total_tokens == 15


def test_provider_close_closes_client() -> None:
    settings = Settings(llm_api_key="test-key")
    fake_client = FakeHTTPClient()
    provider = OpenAICompatibleLLMProvider(settings=settings, client=fake_client)

    provider.close()

    assert fake_client.closed is True
    
    
def test_provider_wraps_http_status_errors() -> None:
    request = httpx.Request(
        "POST",
        "https://example.com/v1/chat/completions",
    )
    response = httpx.Response(
        status_code=429,
        request=request,
        text='{"error":{"message":"rate limited"}}',
    )

    class FailingHTTPResponse:
        text = response.text

        def raise_for_status(self) -> None:
            raise httpx.HTTPStatusError(
                "Too Many Requests",
                request=request,
                response=response,
            )

    class FailingHTTPClient:
        def post(self, url: str, headers: dict, json: dict):
            return FailingHTTPResponse()

        def close(self) -> None:
            return None

    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(),
        client=FailingHTTPClient(),
    )

    with pytest.raises(
        LLMProviderResponseError,
        match="LLM provider HTTP error: 429",
    ) as error_info:
        provider.chat(
            LLMRequest(messages=[LLMMessage(role="user", content="Hello")])
        )

    assert error_info.value.provider == "test-provider"
    assert error_info.value.model == "test-model"
    assert "rate limited" in error_info.value.response_preview