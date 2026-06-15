from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class WatchlistStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class WatchlistItemType(StrEnum):
    MOVIE = "movie"
    SERIES = "series"
    VIDEO = "video"
    BOOK = "book"
    COURSE = "course"
    ARTICLE = "article"
    PLACE = "place"
    OTHER = "other"


class WatchlistAction(StrEnum):
    COMPLETE = "complete"
    MARK_PENDING = "mark_pending"
    ARCHIVE = "archive"


class WatchlistItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", use_enum_values=True)

    id: int
    user_id: int
    title: str
    item_type: WatchlistItemType
    status: WatchlistStatus
    planned_for: datetime | None = None
    source_message_id: int | None = None
    source_memory_id: int | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    archived_at: datetime | None = None
    watchlist_metadata: dict[str, Any] | None = None


class WatchlistUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    action: WatchlistAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value