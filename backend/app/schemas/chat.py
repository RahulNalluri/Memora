from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.schemas.document import (
    ALLOWED_DOCUMENT_MIME_TYPES,
    DocumentSensitivity,
    DocumentStorageProvider,
    DocumentType,
)

from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.retrieval import RetrievalResult


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    conversation_id: int | None = None
    user_id: int = 1
    document_attachment: "ChatDocumentAttachment | None" = None

    @field_validator("message")
    @classmethod
    def strip_and_validate_message(cls, value: str) -> str:
        cleaned_message = value.strip()

        if not cleaned_message:
            raise ValueError("message cannot be empty")

        return cleaned_message


class ChatDocumentAttachment(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    file_name: str = Field(min_length=1, max_length=500)
    file_path: str = Field(min_length=1, max_length=1000)
    mime_type: str = Field(min_length=1, max_length=255)
    file_size: int = Field(ge=0)
    checksum: str = Field(min_length=1, max_length=128)

    title: str | None = Field(default=None, max_length=255)
    document_type: DocumentType | None = None
    owner_name: str | None = Field(default=None, max_length=255)
    sensitivity: DocumentSensitivity | None = None
    storage_provider: DocumentStorageProvider = DocumentStorageProvider.LOCAL

    summary: str | None = Field(default=None, max_length=4000)
    extracted_text: str | None = None
    keywords: list[str] = Field(default_factory=list, max_length=50)
    document_metadata: dict[str, Any] | None = None

    @field_validator(
        "file_name",
        "file_path",
        "mime_type",
        "checksum",
        mode="before",
    )
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = " ".join(str(value).split())

        if not normalized:
            raise ValueError("document attachment text field cannot be empty")

        return normalized

    @field_validator("title", "owner_name", "summary", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = " ".join(value.split())
        return normalized or None

    @field_validator("mime_type")
    @classmethod
    def validate_mime_type(cls, value: str) -> str:
        mime_type = value.strip().lower()

        if mime_type not in ALLOWED_DOCUMENT_MIME_TYPES:
            raise ValueError("Unsupported document MIME type.")

        return mime_type

    @field_validator("checksum")
    @classmethod
    def normalize_checksum(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("keywords", mode="before")
    @classmethod
    def normalize_keywords(cls, values: list[str] | None) -> list[str]:
        if values is None:
            return []

        normalized_keywords: list[str] = []

        for value in values:
            if not isinstance(value, str):
                raise ValueError("Document keywords must be strings.")

            keyword = " ".join(value.lower().split())

            if keyword and keyword not in normalized_keywords:
                normalized_keywords.append(keyword)

        return normalized_keywords[:50]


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
    created_document_id: int | None = None

    returned_document_id: int | None = None
    returned_document_title: str | None = None
    returned_document_file_name: str | None = None
    returned_document_file_path: str | None = None
    returned_document_mime_type: str | None = None
    returned_document_sources: list[str] = Field(default_factory=list)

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
