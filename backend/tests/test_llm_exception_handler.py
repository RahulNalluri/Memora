from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.exception_handlers import (
    llm_provider_exception_handler,
)
from backend.app.services.llm.provider import (
    LLMProviderError,
    LLMProviderResponseError,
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
