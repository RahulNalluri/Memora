from __future__ import annotations

import logging
import time
from collections.abc import Callable
from enum import StrEnum
from typing import Any

import httpx
from pydantic import BaseModel, Field

from backend.app.core.config import Settings


logger = logging.getLogger(__name__)

RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}


class LLMMessage(BaseModel):
    role: str
    content: str


class LLMDataClassification(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"
    SENSITIVE = "sensitive"


class LLMWorkload(StrEnum):
    INTERACTIVE = "interactive"
    BACKGROUND = "background"


class LLMRequest(BaseModel):
    messages: list[LLMMessage]
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(default=800, gt=0)
    data_classification: LLMDataClassification = (
        LLMDataClassification.PRIVATE
    )
    workload: LLMWorkload = LLMWorkload.INTERACTIVE


class LLMResponse(BaseModel):
    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    raw_response: dict[str, Any] | None = None


class LLMProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        provider: str,
        model: str,
        retryable: bool,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.provider = provider
        self.model = model
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class LLMConfigurationError(LLMProviderError):
    pass


class LLMPrivacyRoutingError(LLMProviderError):
    pass


class LLMProviderRequestError(LLMProviderError):
    pass


class LLMProviderResponseError(LLMProviderError):
    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        response_preview: str,
        code: str = "llm_invalid_response",
        retryable: bool = False,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(
            message,
            code=code,
            provider=provider,
            model=model,
            retryable=retryable,
            status_code=status_code,
            retry_after_seconds=retry_after_seconds,
        )
        self.response_preview = response_preview


class OpenAICompatibleLLMProvider:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self.client = client or httpx.Client(
            timeout=settings.llm_request_timeout_seconds
        )
        self.sleeper = sleeper
        self.monotonic = monotonic

    def chat(self, request: LLMRequest) -> LLMResponse:
        if not self.settings.llm_api_key:
            raise LLMConfigurationError(
                "LLM API key is not configured.",
                code="llm_not_configured",
                provider=self.settings.llm_provider,
                model=self.settings.llm_model,
                retryable=False,
            )

        models = self._candidate_models(request=request)

        if not models:
            raise LLMPrivacyRoutingError(
                "No configured LLM model is eligible for this request's "
                "data classification.",
                code="llm_privacy_route_unavailable",
                provider=self.settings.llm_provider,
                model=self.settings.llm_model,
                retryable=False,
            )

        deadline = (
            self.monotonic() + self._total_timeout_seconds(request=request)
        )
        last_error: LLMProviderError | None = None

        for model_index, model in enumerate(models):
            try:
                return self._chat_with_model(
                    request=request,
                    model=model,
                    deadline=deadline,
                )
            except LLMProviderError as error:
                last_error = error
                has_fallback = model_index < len(models) - 1

                if (
                    error.code == "llm_deadline_exceeded"
                    or not error.retryable
                    or not has_fallback
                ):
                    raise

                logger.warning(
                    "LLM model exhausted retries; trying fallback",
                    extra={
                        "provider": error.provider,
                        "model": error.model,
                        "data_classification": (
                            request.data_classification.value
                        ),
                        "error_code": error.code,
                        "status_code": error.status_code,
                    },
                )

        if last_error is not None:
            raise last_error

        raise LLMConfigurationError(
            "No LLM model is configured.",
            code="llm_not_configured",
            provider=self.settings.llm_provider,
            model=self.settings.llm_model,
            retryable=False,
        )

    def close(self) -> None:
        self.client.close()

    def _chat_with_model(
        self,
        *,
        request: LLMRequest,
        model: str,
        deadline: float,
    ) -> LLMResponse:
        max_attempts = self._max_retries(request=request) + 1
        last_error: LLMProviderError | None = None

        for attempt in range(1, max_attempts + 1):
            remaining_seconds = self._remaining_seconds(deadline=deadline)

            if remaining_seconds <= 0:
                raise self._deadline_error(model=model)

            try:
                response = self._send_request(
                    request=request,
                    model=model,
                    timeout_seconds=min(
                        self._request_timeout_seconds(request=request),
                        remaining_seconds,
                    ),
                )
                return self._parse_response(response=response, model=model)
            except LLMProviderError as error:
                last_error = error

                if self._remaining_seconds(deadline=deadline) <= 0:
                    raise self._deadline_error(model=model) from error

                if not error.retryable or attempt >= max_attempts:
                    raise

                delay = self._retry_delay(
                    retry_number=attempt,
                    retry_after_seconds=error.retry_after_seconds,
                )
                remaining_seconds = self._remaining_seconds(
                    deadline=deadline
                )

                if delay >= remaining_seconds:
                    raise self._deadline_error(model=model) from error

                logger.warning(
                    "Retrying transient LLM provider failure",
                    extra={
                        "provider": error.provider,
                        "model": model,
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                        "delay_seconds": delay,
                        "error_code": error.code,
                        "status_code": error.status_code,
                    },
                )
                self.sleeper(delay)

        if last_error is not None:
            raise last_error

        raise RuntimeError("LLM request loop exited unexpectedly")

    def _send_request(
        self,
        *,
        request: LLMRequest,
        model: str,
        timeout_seconds: float,
    ) -> Any:
        try:
            response = self.client.post(
                f"{self.settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.settings.llm_api_key}",
                    "Content-Type": "application/json",
                },
                json=self._request_payload(request=request, model=model),
                timeout=timeout_seconds,
            )
        except httpx.TimeoutException as error:
            raise self._request_error(
                "LLM provider request timed out.",
                code="llm_timeout",
                model=model,
                retryable=True,
            ) from error
        except httpx.RequestError as error:
            raise self._request_error(
                "Could not connect to the LLM provider.",
                code="llm_unavailable",
                model=model,
                retryable=True,
            ) from error

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            status_code = error.response.status_code
            retryable = status_code in RETRYABLE_HTTP_STATUSES
            response_text = error.response.text
            retry_after = self._retry_after_seconds(error.response)

            if status_code == 429:
                code = "llm_rate_limited"
                message = "LLM provider rate limit reached."
            elif status_code in {401, 403}:
                code = "llm_authentication_failed"
                message = "LLM provider authentication failed."
            elif retryable:
                code = "llm_unavailable"
                message = "LLM provider is temporarily unavailable."
            else:
                code = "llm_provider_rejected_request"
                message = f"LLM provider rejected the request ({status_code})."

            raise LLMProviderResponseError(
                message,
                provider=self.settings.llm_provider,
                model=model,
                response_preview=self._preview_payload(response_text),
                code=code,
                retryable=retryable,
                status_code=status_code,
                retry_after_seconds=retry_after,
            ) from error

        return response

    def _request_payload(
        self,
        *,
        request: LLMRequest,
        model: str,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                message.model_dump() for message in request.messages
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        provider_preferences = self._provider_preferences(request=request)

        if provider_preferences:
            payload["provider"] = provider_preferences

        return payload

    @staticmethod
    def _provider_preferences(
        *,
        request: LLMRequest,
    ) -> dict[str, Any]:
        if request.data_classification == LLMDataClassification.PUBLIC:
            return {}

        preferences: dict[str, Any] = {"data_collection": "deny"}

        if request.data_classification == LLMDataClassification.SENSITIVE:
            preferences["zdr"] = True

        return preferences

    def _parse_response(self, *, response: Any, model: str) -> LLMResponse:
        try:
            payload = response.json()
        except ValueError as error:
            raise self._response_error(
                "LLM provider returned a non-JSON response.",
                payload=response.text,
                model=model,
                retryable=True,
            ) from error

        if not isinstance(payload, dict):
            raise self._response_error(
                "LLM provider returned an invalid response shape.",
                payload=payload,
                model=model,
                retryable=True,
            )

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise self._response_error(
                "LLM provider response did not include choices.",
                payload=payload,
                model=model,
                retryable=True,
            )

        choice = choices[0]
        if not isinstance(choice, dict):
            raise self._response_error(
                "LLM provider choice has an invalid shape.",
                payload=payload,
                model=model,
            )

        message = choice.get("message")
        if not isinstance(message, dict):
            raise self._response_error(
                "LLM provider choice did not include a message.",
                payload=payload,
                model=model,
            )

        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise self._response_error(
                "LLM provider message did not include text content.",
                payload=payload,
                model=model,
                retryable=True,
            )

        usage = payload.get("usage", {})
        if not isinstance(usage, dict):
            usage = {}

        return LLMResponse(
            content=content,
            model=payload.get("model", model),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
            raw_response=payload,
        )

    def _candidate_models(self, *, request: LLMRequest) -> list[str]:
        models: list[str] = []
        restricted_models = {
            self._normalize_model_name(model)
            for model in self.settings.llm_public_only_models
            if model.strip()
        }

        for model in [
            self.settings.llm_model,
            *self.settings.llm_fallback_models,
        ]:
            normalized = model.strip()
            if not normalized or normalized in models:
                continue

            if (
                request.data_classification
                != LLMDataClassification.PUBLIC
                and self._normalize_model_name(normalized)
                in restricted_models
            ):
                logger.info(
                    "Skipping privacy-ineligible LLM model",
                    extra={
                        "provider": self.settings.llm_provider,
                        "model": normalized,
                        "data_classification": (
                            request.data_classification.value
                        ),
                    },
                )
                continue

            models.append(normalized)

        return models

    @staticmethod
    def _normalize_model_name(model: str) -> str:
        return model.strip().removesuffix(":free")

    def _request_error(
        self,
        message: str,
        *,
        code: str,
        model: str,
        retryable: bool,
    ) -> LLMProviderRequestError:
        return LLMProviderRequestError(
            message,
            code=code,
            provider=self.settings.llm_provider,
            model=model,
            retryable=retryable,
        )

    def _response_error(
        self,
        message: str,
        *,
        payload: Any,
        model: str,
        retryable: bool = False,
    ) -> LLMProviderResponseError:
        return LLMProviderResponseError(
            message,
            provider=self.settings.llm_provider,
            model=model,
            response_preview=self._preview_payload(payload),
            retryable=retryable,
        )

    def _retry_delay(
        self,
        *,
        retry_number: int,
        retry_after_seconds: float | None,
    ) -> float:
        if retry_after_seconds is not None:
            return min(
                retry_after_seconds,
                self.settings.llm_retry_max_delay_seconds,
            )

        exponential_delay = (
            self.settings.llm_retry_base_delay_seconds
            * (2 ** (retry_number - 1))
        )
        return min(
            exponential_delay,
            self.settings.llm_retry_max_delay_seconds,
        )

    def _request_timeout_seconds(self, *, request: LLMRequest) -> float:
        if request.workload == LLMWorkload.INTERACTIVE:
            return self.settings.llm_interactive_request_timeout_seconds

        return self.settings.llm_request_timeout_seconds

    def _total_timeout_seconds(self, *, request: LLMRequest) -> float:
        if request.workload == LLMWorkload.INTERACTIVE:
            return self.settings.llm_interactive_total_timeout_seconds

        return self.settings.llm_background_total_timeout_seconds

    def _max_retries(self, *, request: LLMRequest) -> int:
        if request.workload == LLMWorkload.INTERACTIVE:
            return self.settings.llm_interactive_max_retries

        return self.settings.llm_max_retries

    def _remaining_seconds(self, *, deadline: float) -> float:
        return max(0.0, deadline - self.monotonic())

    def _deadline_error(self, *, model: str) -> LLMProviderRequestError:
        return self._request_error(
            "LLM request exceeded its total latency budget.",
            code="llm_deadline_exceeded",
            model=model,
            retryable=True,
        )

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        value = response.headers.get("Retry-After")
        if not value:
            return None

        try:
            parsed = float(value)
        except ValueError:
            return None

        return max(0.0, parsed)

    @staticmethod
    def _preview_payload(payload: Any) -> str:
        preview = str(payload)

        if len(preview) > 500:
            return preview[:500] + "..."

        return preview
