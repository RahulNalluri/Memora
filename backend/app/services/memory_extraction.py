from datetime import datetime

from pydantic import ValidationError

from backend.app.prompts.loader import render_prompt
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.llm.json_parser import LLMJSONParseError, parse_llm_json_object
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


class MemoryExtractionServiceError(Exception):
    pass


class MemoryExtractionJSONError(MemoryExtractionServiceError):
    pass


class MemoryExtractionValidationError(MemoryExtractionServiceError):
    pass


class MemoryExtractionService:
    def __init__(self, llm_provider: OpenAICompatibleLLMProvider) -> None:
        self.llm_provider = llm_provider

    def extract(
        self,
        user_message: str,
        discovery_result: DiscoveryResult,
        current_datetime: datetime,
    ) -> MemoryExtractionResult:
        prompt = render_prompt(
            "memory_extraction",
            user_message=user_message,
            discovery_result=discovery_result.model_dump_json(),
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
            raise MemoryExtractionJSONError(
                f"LLM returned invalid memory extraction JSON: {error}"
            ) from error

        try:
            return MemoryExtractionResult(**payload)
        except ValidationError as error:
            raise MemoryExtractionValidationError(
                "LLM returned invalid memory extraction data"
            ) from error