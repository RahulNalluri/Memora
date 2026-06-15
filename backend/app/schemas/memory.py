from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.schemas.discovery import MemoryType
from backend.app.schemas.retrieval import RetrievalResult


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", use_enum_values=True)

    id: int
    user_id: int
    source_message_id: int | None = None
    raw_input: str
    summary: str
    intent: str
    memory_type: MemoryType
    importance_score: int = Field(ge=0, le=10)
    confidence_score: float | None = Field(default=None, ge=0.0, le=1.0)
    should_store: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime
    memory_metadata: dict[str, Any] | None = None


class MemoryListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    user_id: int = 1
    memory_type: MemoryType | None = None
    limit: int = Field(default=20, gt=0, le=100)


class MemorySearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    query: str
    user_id: int = 1
    memory_types: list[MemoryType] = Field(default_factory=list)
    limit: int = Field(default=5, gt=0, le=20)

    @field_validator("query")
    @classmethod
    def strip_and_validate_query(cls, value: str) -> str:
        cleaned_query = value.strip()

        if not cleaned_query:
            raise ValueError("query cannot be empty")

        return cleaned_query

    @field_validator("memory_types")
    @classmethod
    def deduplicate_memory_types(cls, values: list[MemoryType]) -> list[MemoryType]:
        return list(dict.fromkeys(values))


class MemorySearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    query: str
    total_results: int
    results: list[RetrievalResult]