from datetime import datetime

from pydantic import ValidationError

from backend.app.prompts.loader import render_discovery_prompt
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.services.llm.json_parser import LLMJSONParseError, parse_llm_json_object
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


class DiscoveryServiceError(Exception):
    pass


class DiscoveryJSONError(DiscoveryServiceError):
    pass


class DiscoveryValidationError(DiscoveryServiceError):
    pass


class DiscoveryService:
    def __init__(self, llm_provider: OpenAICompatibleLLMProvider) -> None:
        self.llm_provider = llm_provider

    def discover(self, user_message: str, current_datetime: datetime) -> DiscoveryResult:
        prompt = render_discovery_prompt(
            user_message=user_message,
            current_datetime=current_datetime.isoformat(),
        )

        response = self.llm_provider.chat(
            LLMRequest(
                messages=[
                    LLMMessage(
                        role="system",
                        content=prompt,
                    )
                ],
                temperature=0.1,
                max_tokens=800,
            )
        )

        try:
            payload = parse_llm_json_object(response.content)
        except LLMJSONParseError as error:
            raise DiscoveryJSONError(f"LLM returned invalid JSON: {error}") from error

        try:
            return DiscoveryResult(**payload)
        except ValidationError as error:
            raise DiscoveryValidationError("LLM returned invalid discovery data") from error