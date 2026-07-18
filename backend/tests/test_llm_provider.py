from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings
from backend.app.services.llm.provider import (
    LLMConfigurationError,
    LLMDataClassification,
    LLMMessage,
    LLMPrivacyRoutingError,
    LLMProviderRequestError,
    LLMProviderResponseError,
    LLMRequest,
    LLMWorkload,
    OpenAICompatibleLLMProvider,
)


def make_settings(**overrides: Any) -> Settings:
    values = {
        "llm_api_key": "test-key",
        "llm_base_url": "https://example.com/v1",
        "llm_model": "primary-model",
        "llm_provider": "test-provider",
        "llm_max_retries": 0,
        "llm_retry_base_delay_seconds": 1.0,
        "llm_retry_max_delay_seconds": 8.0,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def request_payload() -> LLMRequest:
    return LLMRequest(
        messages=[LLMMessage(role="user", content="Hello")]
    )


def success_payload(model: str = "primary-model") -> dict[str, Any]:
    return {
        "model": model,
        "choices": [
            {"message": {"content": '{"primary_intent":"greeting"}'}}
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
        },
    }


class FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.text = str(payload)

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self.payload


class RecordingHTTPClient:
    def __init__(
        self,
        responder: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        self.responder = responder
        self.requests: list[dict[str, Any]] = []
        self.timeouts: list[float | None] = []
        self.closed = False

    def post(
        self,
        url: str,
        headers: dict[str, str],
        json: dict[str, Any],
        timeout: float | None = None,
    ) -> Any:
        recorded = {"url": url, "headers": headers, "json": json}
        self.requests.append(recorded)
        self.timeouts.append(timeout)

        if self.responder is not None:
            return self.responder(json)

        return FakeHTTPResponse(success_payload(json["model"]))

    def close(self) -> None:
        self.closed = True


def status_response(
    status_code: int,
    *,
    retry_after: str | None = None,
) -> httpx.Response:
    request = httpx.Request(
        "POST",
        "https://example.com/v1/chat/completions",
    )
    headers = {}
    if retry_after is not None:
        headers["Retry-After"] = retry_after

    return httpx.Response(
        status_code=status_code,
        request=request,
        headers=headers,
        text='{"error":{"message":"provider failure"}}',
    )


def test_llm_request_requires_valid_temperature() -> None:
    with pytest.raises(ValidationError):
        LLMRequest(
            messages=[LLMMessage(role="user", content="Hello")],
            temperature=3.0,
        )


def test_llm_request_defaults_to_private_data() -> None:
    assert (
        request_payload().data_classification
        == LLMDataClassification.PRIVATE
    )


def test_provider_requires_api_key() -> None:
    settings = make_settings(llm_api_key=None)
    provider = OpenAICompatibleLLMProvider(
        settings=settings,
        client=RecordingHTTPClient(),
    )

    with pytest.raises(
        LLMConfigurationError,
        match="LLM API key is not configured",
    ) as error_info:
        provider.chat(request_payload())

    assert error_info.value.code == "llm_not_configured"
    assert error_info.value.retryable is False


def test_provider_sends_openai_compatible_request() -> None:
    client = RecordingHTTPClient()
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(),
        client=client,
    )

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

    assert client.requests == [
        {
            "url": "https://example.com/v1/chat/completions",
            "headers": {
                "Authorization": "Bearer test-key",
                "Content-Type": "application/json",
            },
            "json": {
                "model": "primary-model",
                "messages": [
                    {"role": "system", "content": "Classify this message."},
                    {"role": "user", "content": "Hi"},
                ],
                "temperature": 0.2,
                "max_tokens": 100,
                "provider": {"data_collection": "deny"},
            },
        }
    ]
    assert response.content == '{"primary_intent":"greeting"}'
    assert response.model == "primary-model"
    assert response.prompt_tokens == 10
    assert response.completion_tokens == 5
    assert response.total_tokens == 15


def test_public_request_uses_normal_provider_routing() -> None:
    client = RecordingHTTPClient()
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(),
        client=client,
    )

    provider.chat(
        LLMRequest(
            messages=[LLMMessage(role="user", content="Public question")],
            data_classification=LLMDataClassification.PUBLIC,
        )
    )

    assert "provider" not in client.requests[0]["json"]


def test_sensitive_request_requires_non_collection_and_zdr() -> None:
    client = RecordingHTTPClient()
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(),
        client=client,
    )

    provider.chat(
        LLMRequest(
            messages=[
                LLMMessage(role="user", content="Sensitive information")
            ],
            data_classification=LLMDataClassification.SENSITIVE,
        )
    )

    assert client.requests[0]["json"]["provider"] == {
        "data_collection": "deny",
        "zdr": True,
    }


def test_provider_retries_timeout_with_exponential_backoff() -> None:
    request = httpx.Request(
        "POST",
        "https://example.com/v1/chat/completions",
    )

    def timeout(_: dict[str, Any]) -> Any:
        raise httpx.ReadTimeout("timed out", request=request)

    client = RecordingHTTPClient(timeout)
    delays: list[float] = []
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(llm_max_retries=2),
        client=client,
        sleeper=delays.append,
    )

    with pytest.raises(LLMProviderRequestError) as error_info:
        provider.chat(
            request_payload().model_copy(
                update={"workload": LLMWorkload.BACKGROUND}
            )
        )

    assert error_info.value.code == "llm_timeout"
    assert error_info.value.retryable is True
    assert len(client.requests) == 3
    assert delays == [1.0, 2.0]


def test_provider_retries_rate_limit_using_retry_after() -> None:
    responses: list[Any] = [
        status_response(429, retry_after="3"),
        FakeHTTPResponse(success_payload()),
    ]

    def respond(_: dict[str, Any]) -> Any:
        return responses.pop(0)

    client = RecordingHTTPClient(respond)
    delays: list[float] = []
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(llm_max_retries=1),
        client=client,
        sleeper=delays.append,
    )

    response = provider.chat(
        request_payload().model_copy(
            update={"workload": LLMWorkload.BACKGROUND}
        )
    )

    assert response.model == "primary-model"
    assert len(client.requests) == 2
    assert delays == [3.0]


def test_provider_does_not_retry_authentication_failure() -> None:
    response = status_response(401)

    def reject(_: dict[str, Any]) -> Any:
        return response

    client = RecordingHTTPClient(reject)
    delays: list[float] = []
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(llm_max_retries=3),
        client=client,
        sleeper=delays.append,
    )

    with pytest.raises(LLMProviderResponseError) as error_info:
        provider.chat(request_payload())

    assert error_info.value.code == "llm_authentication_failed"
    assert error_info.value.status_code == 401
    assert error_info.value.retryable is False
    assert len(client.requests) == 1
    assert delays == []


def test_provider_uses_fallback_after_retryable_primary_failure() -> None:
    def respond(payload: dict[str, Any]) -> Any:
        if payload["model"] == "primary-model":
            return status_response(503)
        return FakeHTTPResponse(success_payload(payload["model"]))

    client = RecordingHTTPClient(respond)
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(llm_fallback_models=["fallback-model"]),
        client=client,
        sleeper=lambda _: None,
    )

    response = provider.chat(request_payload())

    assert response.model == "fallback-model"
    assert [item["json"]["model"] for item in client.requests] == [
        "primary-model",
        "fallback-model",
    ]


def test_interactive_request_uses_short_timeout_without_same_model_retry() -> None:
    client = RecordingHTTPClient(lambda _: status_response(503))
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_max_retries=3,
            llm_interactive_max_retries=0,
            llm_interactive_request_timeout_seconds=12,
            llm_interactive_total_timeout_seconds=25,
        ),
        client=client,
        sleeper=lambda _: None,
    )

    with pytest.raises(LLMProviderResponseError):
        provider.chat(request_payload())

    assert len(client.requests) == 1
    assert client.timeouts == [12]


def test_interactive_deadline_stops_remaining_fallbacks() -> None:
    models = ["primary-model", "fallback-one", "fallback-two"]

    class FakeClock:
        def __init__(self) -> None:
            self.value = 100.0

        def __call__(self) -> float:
            return self.value

        def advance(self, seconds: float) -> None:
            self.value += seconds

    clock = FakeClock()

    def respond(_: dict[str, Any]) -> Any:
        clock.advance(10)
        return status_response(503)

    client = RecordingHTTPClient(respond)
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_fallback_models=models[1:],
            llm_interactive_request_timeout_seconds=15,
            llm_interactive_total_timeout_seconds=18,
        ),
        client=client,
        sleeper=lambda _: None,
        monotonic=clock,
    )

    with pytest.raises(LLMProviderRequestError) as error_info:
        provider.chat(request_payload())

    assert error_info.value.code == "llm_deadline_exceeded"
    assert [item["json"]["model"] for item in client.requests] == models[:2]
    assert client.timeouts == [15, 8]


def test_public_request_uses_complete_three_model_fallback_chain() -> None:
    primary_model = "google/gemma-4-26b-a4b-it:free"
    first_fallback = "nvidia/nemotron-3-ultra-550b-a55b:free"
    second_fallback = "openai/gpt-oss-20b:free"
    timeout_request = httpx.Request(
        "POST",
        "https://example.com/v1/chat/completions",
    )

    def respond(payload: dict[str, Any]) -> Any:
        if payload["model"] == primary_model:
            return status_response(429)
        if payload["model"] == first_fallback:
            raise httpx.ReadTimeout(
                "Nemotron timed out",
                request=timeout_request,
            )
        return FakeHTTPResponse(success_payload(payload["model"]))

    client = RecordingHTTPClient(respond)
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_model=primary_model,
            llm_fallback_models=[first_fallback, second_fallback],
            llm_public_only_models=[first_fallback, second_fallback],
        ),
        client=client,
        sleeper=lambda _: None,
    )

    response = provider.chat(
        LLMRequest(
            messages=[LLMMessage(role="user", content="Synthetic prompt")],
            data_classification=LLMDataClassification.PUBLIC,
        )
    )

    assert response.model == second_fallback
    assert [item["json"]["model"] for item in client.requests] == [
        primary_model,
        first_fallback,
        second_fallback,
    ]
    assert all("provider" not in item["json"] for item in client.requests)


def test_public_request_reports_last_error_when_all_models_fail() -> None:
    models = [
        "google/gemma-4-26b-a4b-it:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "openai/gpt-oss-20b:free",
    ]
    client = RecordingHTTPClient(lambda _: status_response(503))
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_model=models[0],
            llm_fallback_models=models[1:],
            llm_public_only_models=models[1:],
        ),
        client=client,
        sleeper=lambda _: None,
    )

    with pytest.raises(LLMProviderResponseError) as error_info:
        provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(role="user", content="Synthetic prompt")
                ],
                data_classification=LLMDataClassification.PUBLIC,
            )
        )

    assert error_info.value.model == models[-1]
    assert error_info.value.code == "llm_unavailable"
    assert [item["json"]["model"] for item in client.requests] == models


def test_non_retryable_primary_failure_does_not_use_fallbacks() -> None:
    primary_model = "google/gemma-4-26b-a4b-it:free"
    public_only_models = [
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "openai/gpt-oss-20b:free",
    ]
    client = RecordingHTTPClient(lambda _: status_response(401))
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_model=primary_model,
            llm_fallback_models=public_only_models,
            llm_public_only_models=public_only_models,
        ),
        client=client,
        sleeper=lambda _: None,
    )

    with pytest.raises(LLMProviderResponseError) as error_info:
        provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(role="user", content="Synthetic prompt")
                ],
                data_classification=LLMDataClassification.PUBLIC,
            )
        )

    assert error_info.value.model == primary_model
    assert error_info.value.code == "llm_authentication_failed"
    assert [item["json"]["model"] for item in client.requests] == [
        primary_model
    ]


@pytest.mark.parametrize(
    ("classification", "expected_provider"),
    [
        (
            LLMDataClassification.PRIVATE,
            {"data_collection": "deny"},
        ),
        (
            LLMDataClassification.SENSITIVE,
            {"data_collection": "deny", "zdr": True},
        ),
    ],
)
def test_non_public_request_never_reaches_public_only_fallbacks(
    classification: LLMDataClassification,
    expected_provider: dict[str, Any],
) -> None:
    primary_model = "google/gemma-4-26b-a4b-it:free"
    public_only_models = [
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "openai/gpt-oss-20b:free",
    ]
    client = RecordingHTTPClient(lambda _: status_response(429))
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_model=primary_model,
            llm_fallback_models=public_only_models,
            llm_public_only_models=public_only_models,
        ),
        client=client,
        sleeper=lambda _: None,
    )

    with pytest.raises(LLMProviderResponseError) as error_info:
        provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(role="user", content="Personal information")
                ],
                data_classification=classification,
            )
        )

    assert error_info.value.model == primary_model
    assert error_info.value.code == "llm_rate_limited"
    assert [item["json"]["model"] for item in client.requests] == [
        primary_model
    ]
    assert client.requests[0]["json"]["provider"] == expected_provider


def test_public_request_can_use_public_only_fallback() -> None:
    def respond(payload: dict[str, Any]) -> Any:
        if payload["model"] == "primary-model":
            return status_response(503)
        return FakeHTTPResponse(success_payload(payload["model"]))

    client = RecordingHTTPClient(respond)
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_fallback_models=["public-fallback:free"],
            llm_public_only_models=["public-fallback"],
        ),
        client=client,
        sleeper=lambda _: None,
    )

    response = provider.chat(
        LLMRequest(
            messages=[LLMMessage(role="user", content="Public question")],
            data_classification="public",
        )
    )

    assert response.model == "public-fallback:free"
    assert [item["json"]["model"] for item in client.requests] == [
        "primary-model",
        "public-fallback:free",
    ]


@pytest.mark.parametrize("classification", ["private", "sensitive"])
def test_non_public_request_skips_public_only_fallback(
    classification: str,
) -> None:
    client = RecordingHTTPClient(
        lambda _: status_response(503)
    )
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_fallback_models=["public-fallback:free"],
            llm_public_only_models=["public-fallback"],
        ),
        client=client,
        sleeper=lambda _: None,
    )

    with pytest.raises(LLMProviderResponseError) as error_info:
        provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(role="user", content="Personal information")
                ],
                data_classification=classification,
            )
        )

    assert error_info.value.code == "llm_unavailable"
    assert [item["json"]["model"] for item in client.requests] == [
        "primary-model"
    ]


def test_provider_fails_closed_when_every_model_is_public_only() -> None:
    client = RecordingHTTPClient()
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_model="public-primary:free",
            llm_fallback_models=["public-fallback:free"],
            llm_public_only_models=[
                "public-primary",
                "public-fallback",
            ],
        ),
        client=client,
    )

    with pytest.raises(
        LLMPrivacyRoutingError,
        match="No configured LLM model is eligible",
    ) as error_info:
        provider.chat(request_payload())

    assert error_info.value.code == "llm_privacy_route_unavailable"
    assert error_info.value.retryable is False
    assert client.requests == []


def test_private_request_skips_restricted_primary_for_eligible_fallback() -> None:
    client = RecordingHTTPClient()
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(
            llm_model="public-primary:free",
            llm_fallback_models=["private-fallback"],
            llm_public_only_models=["public-primary"],
        ),
        client=client,
    )

    response = provider.chat(request_payload())

    assert response.model == "private-fallback"
    assert [item["json"]["model"] for item in client.requests] == [
        "private-fallback"
    ]


def test_provider_close_closes_client() -> None:
    client = RecordingHTTPClient()
    provider = OpenAICompatibleLLMProvider(
        settings=make_settings(),
        client=client,
    )

    provider.close()

    assert client.closed is True
