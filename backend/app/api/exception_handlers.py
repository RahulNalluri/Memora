from __future__ import annotations

import logging
import math

from fastapi import Request, status
from fastapi.responses import JSONResponse

from backend.app.services.discovery import DiscoveryServiceError
from backend.app.services.llm.provider import LLMProviderError
from backend.app.services.memory_extraction import (
    MemoryExtractionServiceError,
)


logger = logging.getLogger(__name__)


def _public_error(error: LLMProviderError) -> tuple[int, str]:
    if error.code == "llm_rate_limited":
        return (
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Memora's AI provider is busy. Please try again shortly.",
        )
    if error.code in {"llm_timeout", "llm_deadline_exceeded"}:
        return (
            status.HTTP_504_GATEWAY_TIMEOUT,
            "Memora's AI provider took too long to respond.",
        )
    if error.code in {
        "llm_not_configured",
        "llm_authentication_failed",
    }:
        return (
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Memora's AI provider is not configured correctly.",
        )
    if error.code == "llm_unavailable":
        return (
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Memora's AI provider is temporarily unavailable.",
        )
    if error.code == "llm_privacy_route_unavailable":
        return (
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No privacy-compatible AI model is currently available.",
        )

    return (
        status.HTTP_502_BAD_GATEWAY,
        "Memora received an invalid response from its AI provider.",
    )


async def llm_provider_exception_handler(
    request: Request,
    error: LLMProviderError,
) -> JSONResponse:
    status_code, message = _public_error(error)
    headers: dict[str, str] = {}

    if error.retry_after_seconds is not None:
        headers["Retry-After"] = str(
            max(0, math.ceil(error.retry_after_seconds))
        )

    logger.error(
        "LLM provider request failed",
        extra={
            "path": request.url.path,
            "provider": error.provider,
            "model": error.model,
            "error_code": error.code,
            "provider_status_code": error.status_code,
            "retryable": error.retryable,
        },
    )

    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "detail": {
                "code": error.code,
                "message": message,
                "retryable": error.retryable,
            }
        },
    )


async def llm_structured_output_exception_handler(
    request: Request,
    error: DiscoveryServiceError | MemoryExtractionServiceError,
) -> JSONResponse:
    logger.error(
        "LLM structured output recovery failed",
        extra={
            "path": request.url.path,
            "error_type": type(error).__name__,
            "retryable": True,
        },
    )

    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY,
        content={
            "detail": {
                "code": "llm_structured_output_invalid",
                "message": (
                    "Memora could not understand the AI response. "
                    "Please try again."
                ),
                "retryable": True,
            }
        },
    )
