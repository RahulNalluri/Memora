
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AdminUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    email: str = Field(min_length=3, max_length=255)
    display_name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=1, max_length=50)
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("display_name", "role")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return " ".join(value.split())


class AdminUserListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_inactive: bool = False
    role: str | None = Field(default=None, max_length=50)
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("role")
    @classmethod
    def normalize_role(cls, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = value.strip().lower()
        return normalized or None
