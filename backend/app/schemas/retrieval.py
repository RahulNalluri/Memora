from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RetrievalSource(StrEnum):
    KEYWORD = "keyword"
    ENTITY = "entity"
    METADATA = "metadata"
    VECTOR = "vector"


class RetrievalResult(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    memory_id: int
    summary: str = Field(min_length=1)
    memory_type: str = Field(min_length=1)
    score: float = Field(ge=0.0)
    sources: list[RetrievalSource] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)

    @field_validator("summary", "memory_type")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        return value.strip()

    @field_validator("sources", "matched_terms")
    @classmethod
    def deduplicate_lists(cls, values: list) -> list:
        return list(dict.fromkeys(values))


class RetrievalQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    user_id: int = 1
    limit: int = Field(default=5, gt=0, le=20)
    memory_types: list[str] = Field(default_factory=list)

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        return value.strip()

    @field_validator("memory_types")
    @classmethod
    def normalize_memory_types(cls, values: list[str]) -> list[str]:
        normalized = []

        for value in values:
            memory_type = value.strip().lower()

            if not memory_type:
                continue

            if memory_type not in normalized:
                normalized.append(memory_type)

        return normalized