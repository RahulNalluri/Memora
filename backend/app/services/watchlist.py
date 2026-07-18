from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.datetime import utc_now_naive
from backend.app.db.models import Memory, Message, WatchlistItem


VALID_WATCHLIST_STATUSES = {"pending", "completed", "archived"}
VALID_WATCHLIST_ITEM_TYPES = {
    "movie",
    "series",
    "video",
    "book",
    "course",
    "article",
    "place",
    "other",
}


class WatchlistServiceError(Exception):
    pass


class EmptyWatchlistTitleError(WatchlistServiceError):
    pass


class InvalidWatchlistStatusError(WatchlistServiceError):
    pass


class InvalidWatchlistItemTypeError(WatchlistServiceError):
    pass


class WatchlistItemNotFoundError(WatchlistServiceError):
    pass


class WatchlistSourceNotFoundError(WatchlistServiceError):
    pass


class WatchlistService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_item(
        self,
        title: str,
        item_type: str = "other",
        planned_for: datetime | None = None,
        source_message_id: int | None = None,
        source_memory_id: int | None = None,
        watchlist_metadata: dict | None = None,
        user_id: int | None = None,
    ) -> WatchlistItem:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_title = self._normalize_required_text(title)
        normalized_item_type = self._normalize_item_type(item_type)

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=source_message_id,
            source_memory_id=source_memory_id,
        )

        try:
            item = WatchlistItem(
                user_id=resolved_user_id,
                title=normalized_title,
                item_type=normalized_item_type,
                status="pending",
                planned_for=planned_for,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                watchlist_metadata=watchlist_metadata or {},
            )

            self.db.add(item)
            self.db.commit()
            self.db.refresh(item)

            return item
        except Exception:
            self.db.rollback()
            raise

    def get_item(
        self,
        item_id: int,
        user_id: int | None = None,
    ) -> WatchlistItem | None:
        return (
            self.db.query(WatchlistItem)
            .filter(
                WatchlistItem.id == item_id,
                WatchlistItem.user_id == (user_id or self.settings.default_user_id),
            )
            .first()
        )

    def list_items(
        self,
        status: str | None = None,
        item_type: str | None = None,
        include_archived: bool = False,
        user_id: int | None = None,
    ) -> list[WatchlistItem]:
        resolved_user_id = user_id or self.settings.default_user_id

        query = self.db.query(WatchlistItem).filter(
            WatchlistItem.user_id == resolved_user_id
        )

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(WatchlistItem.status == normalized_status)
        elif not include_archived:
            query = query.filter(WatchlistItem.status != "archived")

        if item_type is not None:
            normalized_item_type = self._normalize_item_type(item_type)
            query = query.filter(WatchlistItem.item_type == normalized_item_type)

        return query.order_by(WatchlistItem.created_at.desc(), WatchlistItem.id.desc()).all()

    def mark_completed(
        self,
        item_id: int,
        user_id: int | None = None,
    ) -> WatchlistItem:
        item = self._get_required_item(item_id=item_id, user_id=user_id)

        item.status = "completed"
        item.completed_at = self._utc_now()
        item.archived_at = None

        return self._commit_item(item)

    def mark_pending(
        self,
        item_id: int,
        user_id: int | None = None,
    ) -> WatchlistItem:
        item = self._get_required_item(item_id=item_id, user_id=user_id)

        item.status = "pending"
        item.completed_at = None
        item.archived_at = None

        return self._commit_item(item)

    def archive_item(
        self,
        item_id: int,
        user_id: int | None = None,
    ) -> WatchlistItem:
        item = self._get_required_item(item_id=item_id, user_id=user_id)

        item.status = "archived"
        item.archived_at = self._utc_now()

        return self._commit_item(item)

    def _commit_item(self, item: WatchlistItem) -> WatchlistItem:
        try:
            self.db.commit()
            self.db.refresh(item)
            return item
        except Exception:
            self.db.rollback()
            raise

    def _get_required_item(
        self,
        item_id: int,
        user_id: int | None = None,
    ) -> WatchlistItem:
        item = self.get_item(item_id=item_id, user_id=user_id)

        if item is None:
            raise WatchlistItemNotFoundError(f"Watchlist item not found: {item_id}")

        return item

    def _normalize_required_text(self, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise EmptyWatchlistTitleError("Watchlist item title cannot be empty")

        return normalized

    def _normalize_status(self, status: str) -> str:
        normalized_status = status.strip().lower()

        if normalized_status not in VALID_WATCHLIST_STATUSES:
            raise InvalidWatchlistStatusError(
                f"Invalid watchlist status: {status}"
            )

        return normalized_status

    def _normalize_item_type(self, item_type: str) -> str:
        normalized_item_type = item_type.strip().lower()

        if normalized_item_type not in VALID_WATCHLIST_ITEM_TYPES:
            raise InvalidWatchlistItemTypeError(
                f"Invalid watchlist item type: {item_type}"
            )

        return normalized_item_type

    def _ensure_sources_exist(
        self,
        user_id: int,
        source_message_id: int | None,
        source_memory_id: int | None,
    ) -> None:
        if source_message_id is not None:
            message = (
                self.db.query(Message)
                .filter(
                    Message.id == source_message_id,
                    Message.user_id == user_id,
                )
                .first()
            )

            if message is None:
                raise WatchlistSourceNotFoundError(
                    f"Source message not found: {source_message_id}"
                )

        if source_memory_id is not None:
            memory = (
                self.db.query(Memory)
                .filter(
                    Memory.id == source_memory_id,
                    Memory.user_id == user_id,
                    Memory.is_active.is_(True),
                )
                .first()
            )

            if memory is None:
                raise WatchlistSourceNotFoundError(
                    f"Source memory not found: {source_memory_id}"
                )

    def _utc_now(self) -> datetime:
        return utc_now_naive()
