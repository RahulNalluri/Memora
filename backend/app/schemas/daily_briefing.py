from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class DailyBriefingStatus(StrEnum):
    DRAFT = "draft"
    GENERATED = "generated"
    FAILED = "failed"
    ARCHIVED = "archived"


class DailyBriefingSectionType(StrEnum):
    EMAILS = "emails"
    BIRTHDAYS = "birthdays"
    HABITS = "habits"
    TASKS = "tasks"
    REMINDERS = "reminders"
    WATCHLIST = "watchlist"
    MEMORIES = "memories"


class DailyBriefingPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class DailyBriefingSourceItem(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    source_type: DailyBriefingSectionType
    source_id: int | None = None
    source_external_id: str | None = None
    title: str
    summary: str | None = None
    priority: DailyBriefingPriority = DailyBriefingPriority.MEDIUM
    due_at: datetime | None = None
    url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise ValueError("Source item title cannot be empty.")

        return cleaned

    @field_validator("summary", "url", "source_external_id")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned = value.strip()
        return cleaned or None

    @field_validator("source_type", "priority", mode="before")
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_source_identity(self):
        if self.source_id is None and self.source_external_id is None:
            raise ValueError(
                "Source item must include source_id or source_external_id."
            )

        return self


class DailyBriefingSection(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    section_type: DailyBriefingSectionType
    title: str
    items: list[DailyBriefingSourceItem] = Field(default_factory=list)
    summary: str | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise ValueError("Briefing section title cannot be empty.")

        return cleaned

    @field_validator("summary")
    @classmethod
    def normalize_summary(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned = value.strip()
        return cleaned or None

    @field_validator("section_type", mode="before")
    @classmethod
    def normalize_section_type(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value


class DailyBriefingCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    briefing_date: date
    title: str = "Daily Briefing"
    sections: list[DailyBriefingSection] = Field(default_factory=list)
    generated_text: str | None = None
    status: DailyBriefingStatus = DailyBriefingStatus.DRAFT
    source_counts: dict[str, int] = Field(default_factory=dict)
    briefing_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise ValueError("Daily briefing title cannot be empty.")

        return cleaned

    @field_validator("generated_text")
    @classmethod
    def normalize_generated_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned = value.strip()
        return cleaned or None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("source_counts")
    @classmethod
    def validate_source_counts(
        cls,
        value: dict[str, int],
    ) -> dict[str, int]:
        cleaned: dict[str, int] = {}

        for key, count in value.items():
            normalized_key = key.strip().lower()

            if not normalized_key:
                raise ValueError("Source count key cannot be empty.")

            if count < 0:
                raise ValueError("Source count cannot be negative.")

            cleaned[normalized_key] = count

        return cleaned


class DailyBriefingRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int
    user_id: int
    briefing_date: date
    title: str
    status: DailyBriefingStatus
    sections: list[DailyBriefingSection] = Field(default_factory=list)
    generated_text: str | None = None
    source_counts: dict[str, int] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    generated_at: datetime | None = None
    archived_at: datetime | None = None
    error_message: str | None = None
    briefing_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise ValueError("Daily briefing title cannot be empty.")

        return cleaned

    @field_validator("generated_text", "error_message")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned = value.strip()
        return cleaned or None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("source_counts")
    @classmethod
    def validate_source_counts(
        cls,
        value: dict[str, int],
    ) -> dict[str, int]:
        cleaned: dict[str, int] = {}

        for key, count in value.items():
            normalized_key = key.strip().lower()

            if not normalized_key:
                raise ValueError("Source count key cannot be empty.")

            if count < 0:
                raise ValueError("Source count cannot be negative.")

            cleaned[normalized_key] = count

        return cleaned

    @model_validator(mode="after")
    def validate_status_timestamps(self):
        if self.status == DailyBriefingStatus.GENERATED and self.generated_at is None:
            raise ValueError("Generated briefings must include generated_at.")

        if self.status == DailyBriefingStatus.FAILED and self.error_message is None:
            raise ValueError("Failed briefings must include error_message.")

        if self.status == DailyBriefingStatus.ARCHIVED and self.archived_at is None:
            raise ValueError("Archived briefings must include archived_at.")

        return self


class DailyBriefingListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    status: DailyBriefingStatus | None = None
    limit: int = Field(default=30, ge=1, le=100)

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value
    
class DailyBriefingGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    briefing_date: date | None = None
    timezone: str = "Asia/Kolkata"
    force_regenerate: bool = False

    @field_validator("timezone")
    @classmethod
    def normalize_timezone(cls, value: str) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise ValueError("Daily briefing timezone cannot be empty.")

        return cleaned


class DailyBriefingRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    briefing: DailyBriefingRead
    notification_id: int | None = None
    created_new_briefing: bool
    reused_existing_briefing: bool