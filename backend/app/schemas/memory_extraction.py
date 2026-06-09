from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.schemas.discovery import MemoryType


class ExtractedEntity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=255)
    type: str = Field(min_length=1, max_length=80)
    normalized_value: str | None = Field(default=None, max_length=255)

    @field_validator("text", "type", "normalized_value")
    @classmethod
    def strip_string_values(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()


class MemoryExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    raw_input: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    intent: str = Field(min_length=1, max_length=80)
    memory_type: MemoryType
    importance_score: int = Field(ge=0, le=10)
    confidence_score: float = Field(ge=0.0, le=1.0)
    entities: list[ExtractedEntity] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("raw_input", "summary", "intent")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        return value.strip()

    @field_validator("keywords")
    @classmethod
    def normalize_keywords(cls, keywords: list[str]) -> list[str]:
        normalized_keywords = []

        for keyword in keywords:
            normalized_keyword = keyword.strip().lower()

            if not normalized_keyword:
                continue

            if normalized_keyword not in normalized_keywords:
                normalized_keywords.append(normalized_keyword)

        return normalized_keywords

    @model_validator(mode="after")
    def validate_memory_extraction(self) -> "MemoryExtractionResult":
        if self.importance_score == 0 and self.metadata.get("unsafe_sensitive_data") is not True:
            raise ValueError(
                "importance_score can be 0 only when unsafe_sensitive_data is true"
            )

        return self