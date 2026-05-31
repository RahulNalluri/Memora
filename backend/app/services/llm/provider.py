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
        response.raise_for_status()

        payload = response.json()
        choice = payload["choices"][0]
        usage = payload.get("usage", {})

        return LLMResponse(
            content=choice["message"]["content"],
            model=payload.get("model", self.settings.llm_model),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
            raw_response=payload,
        )

    def close(self) -> None:
        self.client.close()