from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.retrieval import RetrievalResult


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    conversation_id: int | None = None
    user_id: int = 1

    @field_validator("message")
    @classmethod
    def strip_and_validate_message(cls, value: str) -> str:
        cleaned_message = value.strip()

        if not cleaned_message:
            raise ValueError("message cannot be empty")

        return cleaned_message


class ChatResponse(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    assistant_response: str
    conversation_id: int
    user_message_id: int
    assistant_message_id: int | None = None

    discovery: DiscoveryResult

    saved_memory_id: int | None = None
    created_task_id: int | None = None
    created_watchlist_item_id: int | None = None
    created_reminder_id: int | None = None
    created_notification_id: int | None = None
    created_habit_id: int | None = None
    created_birthday_id: int | None = None

    retrieval_results: list[RetrievalResult] = Field(
        default_factory=list
    )
    retrieved_context: str | None = None

    @field_validator("assistant_response")
    @classmethod
    def strip_and_validate_assistant_response(cls, value: str) -> str:
        cleaned_response = value.strip()

        if not cleaned_response:
            raise ValueError("assistant_response cannot be empty")

        return cleaned_response
