from typing import Any

import httpx
from pydantic import BaseModel, Field

from backend.app.core.config import Settings


class LLMMessage(BaseModel):
    role: str
    content: str


class LLMRequest(BaseModel):
    messages: list[LLMMessage]
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(default=800, gt=0)


class LLMResponse(BaseModel):
    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    raw_response: dict[str, Any] | None = None


class LLMProviderError(Exception):
    pass


class LLMProviderResponseError(LLMProviderError):
    def __init__(
        self,
        message: str,
        *,
        provider: str,
        model: str,
        response_preview: str,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.model = model
        self.response_preview = response_preview


class OpenAICompatibleLLMProvider:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        self.client = client or httpx.Client(timeout=60)

    def chat(self, request: LLMRequest) -> LLMResponse:
        if not self.settings.llm_api_key:
            raise ValueError("LLM API key is not configured")

        response = self.client.post(
            f"{self.settings.llm_base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.settings.llm_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.settings.llm_model,
                "messages": [message.model_dump() for message in request.messages],
                "temperature": request.temperature,
                "max_tokens": request.max_tokens,
            },
        )
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            response_text = error.response.text if error.response is not None else ""

            raise LLMProviderResponseError(
                f"LLM provider HTTP error: {error.response.status_code}",
                provider=self.settings.llm_provider,
                model=self.settings.llm_model,
                response_preview=self._preview_payload(response_text),
            ) from error

        try:
            payload = response.json()
        except ValueError as error:
            raise self._response_error(
                "LLM provider returned non-JSON response",
                payload=response.text,
            ) from error

        if not isinstance(payload, dict):
            raise self._response_error(
                "LLM provider returned invalid response shape",
                payload=payload,
            )

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise self._response_error(
                "LLM provider response did not include choices",
                payload=payload,
            )

        choice = choices[0]
        if not isinstance(choice, dict):
            raise self._response_error(
                "LLM provider choice has invalid shape",
                payload=payload,
            )

        message = choice.get("message")
        if not isinstance(message, dict):
            raise self._response_error(
                "LLM provider choice did not include a message",
                payload=payload,
            )

        content = message.get("content")
        if not isinstance(content, str):
            raise self._response_error(
                "LLM provider message did not include text content",
                payload=payload,
            )

        usage = payload.get("usage", {})
        if not isinstance(usage, dict):
            usage = {}

        return LLMResponse(
            content=content,
            model=payload.get("model", self.settings.llm_model),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
            raw_response=payload,
        )

    def close(self) -> None:
        self.client.close()

    def _response_error(
        self,
        message: str,
        *,
        payload: Any,
    ) -> LLMProviderResponseError:
        return LLMProviderResponseError(
            message,
            provider=self.settings.llm_provider,
            model=self.settings.llm_model,
            response_preview=self._preview_payload(payload),
        )

    def _preview_payload(
        self,
        payload: Any,
    ) -> str:
        preview = str(payload)

        if len(preview) > 500:
            return preview[:500] + "..."

        return preview
