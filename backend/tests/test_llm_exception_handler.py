from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.exception_handlers import (
    llm_provider_exception_handler,
    llm_structured_output_exception_handler,
)
from backend.app.services.discovery import (
    DiscoveryJSONError,
    DiscoveryServiceError,
)
from backend.app.services.llm.provider import (
    LLMPrivacyRoutingError,
    LLMProviderError,
    LLMProviderRequestError,
    LLMProviderResponseError,
)
from backend.app.services.memory_extraction import (
    MemoryExtractionServiceError,
    MemoryExtractionValidationError,
)


def create_test_client(error: LLMProviderError) -> TestClient:
    app = FastAPI()
    app.add_exception_handler(
        LLMProviderError,
        llm_provider_exception_handler,
    )

    @app.get("/fail")
    def fail() -> None:
        raise error

    return TestClient(app)


def create_structured_error_client(
    error: DiscoveryServiceError | MemoryExtractionServiceError,
) -> TestClient:
    app = FastAPI()
    app.add_exception_handler(
        DiscoveryServiceError,
        llm_structured_output_exception_handler,
    )
    app.add_exception_handler(
        MemoryExtractionServiceError,
        llm_structured_output_exception_handler,
    )

    @app.get("/fail")
    def fail() -> None:
        raise error

    return TestClient(app)


def test_rate_limit_error_returns_safe_structured_response() -> None:
    client = create_test_client(
        LLMProviderResponseError(
            "Private upstream details",
            provider="openrouter",
            model="test-model",
            response_preview="secret provider payload",
            code="llm_rate_limited",
            retryable=True,
            status_code=429,
            retry_after_seconds=2.2,
        )
    )

    response = client.get("/fail")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3"
    assert response.json() == {
        "detail": {
            "code": "llm_rate_limited",
            "message": (
                "Memora's AI provider is busy. Please try again shortly."
            ),
            "retryable": True,
        }
    }
    assert "Private upstream details" not in response.text
    assert "secret provider payload" not in response.text


def test_provider_authentication_error_returns_service_unavailable() -> None:
    client = create_test_client(
        LLMProviderResponseError(
            "Invalid API key",
            provider="openrouter",
            model="test-model",
            response_preview="upstream response",
            code="llm_authentication_failed",
            retryable=False,
            status_code=401,
        )
    )

    response = client.get("/fail")

    assert response.status_code == 503
    assert response.json()["detail"] == {
        "code": "llm_authentication_failed",
        "message": "Memora's AI provider is not configured correctly.",
        "retryable": False,
    }


def test_privacy_routing_error_returns_safe_service_unavailable() -> None:
    client = create_test_client(
        LLMPrivacyRoutingError(
            "Private routing details",
            code="llm_privacy_route_unavailable",
            provider="openrouter",
            model="restricted-model",
            retryable=False,
        )
    )

    response = client.get("/fail")

    assert response.status_code == 503
    assert response.json()["detail"] == {
        "code": "llm_privacy_route_unavailable",
        "message": "No privacy-compatible AI model is currently available.",
        "retryable": False,
    }
    assert "Private routing details" not in response.text


def test_total_deadline_error_returns_gateway_timeout() -> None:
    client = create_test_client(
        LLMProviderRequestError(
            "Private latency details",
            code="llm_deadline_exceeded",
            provider="openrouter",
            model="test-model",
            retryable=True,
        )
    )

    response = client.get("/fail")

    assert response.status_code == 504
    assert response.json()["detail"] == {
        "code": "llm_deadline_exceeded",
        "message": "Memora's AI provider took too long to respond.",
        "retryable": True,
    }
    assert "Private latency details" not in response.text


@pytest.mark.parametrize(
    "error",
    [
        DiscoveryJSONError(
            "Private malformed discovery response: secret prompt data"
        ),
        MemoryExtractionValidationError(
            "Private validation details: sensitive memory data"
        ),
    ],
)
def test_structured_output_error_returns_safe_retryable_response(
    error: DiscoveryServiceError | MemoryExtractionServiceError,
) -> None:
    client = create_structured_error_client(error)

    response = client.get("/fail")

    assert response.status_code == 502
    assert response.json() == {
        "detail": {
            "code": "llm_structured_output_invalid",
            "message": (
                "Memora could not understand the AI response. "
                "Please try again."
            ),
            "retryable": True,
        }
    }
    assert str(error) not in response.text
