from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ALLOWED_DOCUMENT_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/jpeg",
    "image/png",
    "image/webp",
    "text/plain",
}


class DocumentType(StrEnum):
    IDENTITY = "identity"
    INCOME_CERTIFICATE = "income_certificate"
    CERTIFICATE = "certificate"
    RESUME = "resume"
    BILL = "bill"
    MEDICAL = "medical"
    EDUCATION = "education"
    LEGAL = "legal"
    OTHER = "other"


class DocumentStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class DocumentProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class DocumentSensitivity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    RESTRICTED = "restricted"


class DocumentStorageProvider(StrEnum):
    LOCAL = "local"
    S3 = "s3"
    GOOGLE_DRIVE = "google_drive"
    OTHER = "other"


class DocumentAction(StrEnum):
    ARCHIVE = "archive"
    RESTORE = "restore"


class DocumentBase(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    title: str = Field(min_length=1, max_length=255)
    document_type: DocumentType = DocumentType.OTHER
    owner_name: str | None = Field(default=None, max_length=255)

    file_name: str = Field(min_length=1, max_length=500)
    file_extension: str | None = Field(default=None, max_length=30)
    file_path: str = Field(min_length=1, max_length=1000)
    mime_type: str = Field(min_length=1, max_length=255)
    file_size: int = Field(ge=0)
    checksum: str = Field(min_length=1, max_length=128)
    storage_provider: DocumentStorageProvider = DocumentStorageProvider.LOCAL

    sensitivity: DocumentSensitivity = DocumentSensitivity.MEDIUM
    processing_status: DocumentProcessingStatus = (
        DocumentProcessingStatus.PENDING
    )
    extraction_error: str | None = Field(default=None, max_length=4000)

    summary: str | None = Field(default=None, max_length=4000)
    extracted_text: str | None = None
    keywords: list[str] = Field(default_factory=list, max_length=50)

    issued_at: datetime | None = None
    expires_at: datetime | None = None
    document_date: datetime | None = None

    version: int = Field(default=1, ge=1)
    parent_document_id: int | None = Field(default=None, gt=0)
    vector_document_id: str | None = Field(default=None, max_length=255)

    source_message_id: int | None = Field(default=None, gt=0)
    source_memory_id: int | None = Field(default=None, gt=0)
    document_metadata: dict[str, Any] | None = None

    @field_validator("title", "file_name", "file_path", "mime_type", "checksum")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = " ".join(value.split())

        if not normalized:
            raise ValueError("Document text field cannot be empty.")

        return normalized

    @field_validator(
        "owner_name",
        "summary",
        "extraction_error",
        "file_extension",
        "vector_document_id",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = " ".join(value.split())
        return normalized or None

    @field_validator("checksum")
    @classmethod
    def normalize_checksum(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("file_extension")
    @classmethod
    def normalize_file_extension(cls, value: str | None) -> str | None:
        if value is None:
            return None

        extension = value.strip().lower().lstrip(".")
        return extension or None

    @field_validator("mime_type")
    @classmethod
    def validate_mime_type(cls, value: str) -> str:
        mime_type = value.strip().lower()

        if mime_type not in ALLOWED_DOCUMENT_MIME_TYPES:
            raise ValueError("Unsupported document MIME type.")

        return mime_type

    @field_validator(
        "document_type",
        "storage_provider",
        "sensitivity",
        "processing_status",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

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

    @model_validator(mode="after")
    def validate_document_dates_and_processing(self):
        if (
            self.expires_at is not None
            and self.issued_at is not None
            and self.expires_at < self.issued_at
        ):
            raise ValueError("Document expires_at cannot be earlier than issued_at.")

        if (
            self.processing_status == DocumentProcessingStatus.FAILED
            and not self.extraction_error
        ):
            raise ValueError(
                "Document extraction_error is required when processing failed."
            )

        if (
            self.processing_status != DocumentProcessingStatus.FAILED
            and self.extraction_error is not None
        ):
            raise ValueError(
                "Document extraction_error is only allowed for failed processing."
            )

        return self


class DocumentCreateRequest(DocumentBase):
    pass


class DocumentRead(DocumentBase):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int
    user_id: int
    status: DocumentStatus
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class DocumentSearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    query: str | None = Field(default=None, max_length=500)
    owner_name: str | None = Field(default=None, max_length=255)
    document_type: DocumentType | None = None
    sensitivity: DocumentSensitivity | None = None
    processing_status: DocumentProcessingStatus | None = None
    status: DocumentStatus = DocumentStatus.ACTIVE
    created_before: datetime | None = None
    created_after: datetime | None = None
    expires_before: datetime | None = None
    expires_after: datetime | None = None
    limit: int = Field(default=20, ge=1, le=100)

    @field_validator("query", "owner_name")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = " ".join(value.split())
        return normalized or None

    @field_validator(
        "document_type",
        "status",
        "sensitivity",
        "processing_status",
        mode="before",
    )
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def validate_date_ranges(self):
        if (
            self.created_before is not None
            and self.created_after is not None
            and self.created_before < self.created_after
        ):
            raise ValueError(
                "Document created_before cannot be earlier than created_after."
            )

        if (
            self.expires_before is not None
            and self.expires_after is not None
            and self.expires_before < self.expires_after
        ):
            raise ValueError(
                "Document expires_before cannot be earlier than expires_after."
            )

        return self


class DocumentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    action: DocumentAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value
