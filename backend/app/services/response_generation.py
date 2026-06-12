from datetime import datetime

from backend.app.prompts.loader import render_prompt
from backend.app.services.llm.provider import (
    LLMMessage,
    LLMRequest,
    OpenAICompatibleLLMProvider,
)


class ResponseGenerationServiceError(Exception):
    pass


class EmptyUserMessageError(ResponseGenerationServiceError):
    pass


class EmptyAssistantResponseError(ResponseGenerationServiceError):
    pass


class ResponseGenerationService:
    def __init__(self, llm_provider: OpenAICompatibleLLMProvider) -> None:
        self.llm_provider = llm_provider

    def generate_response(
        self,
        user_message: str,
        retrieved_context: str,
        current_datetime: datetime,
    ) -> str:
        cleaned_user_message = self._clean_user_message(user_message)
        cleaned_retrieved_context = (
            retrieved_context.strip() or "No relevant memories were found."
        )

        prompt = render_prompt(
            "response_generation",
            user_message=cleaned_user_message,
            retrieved_context=cleaned_retrieved_context,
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
                temperature=0.2,
                max_tokens=500,
            )
        )

        assistant_response = response.content.strip()

        if not assistant_response:
            raise EmptyAssistantResponseError("LLM returned an empty assistant response")

        return assistant_response

    def _clean_user_message(self, user_message: str) -> str:
        cleaned_user_message = user_message.strip()

        if not cleaned_user_message:
            raise EmptyUserMessageError("User message cannot be empty")

        return cleaned_user_message