from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.datetime import (
    INDIA_TIMEZONE,
    to_utc,
    to_utc_naive,
    utc_now,
    utc_now_naive,
)
from backend.app.db.models import Memory, Message, Reminder


VALID_REMINDER_STATUSES = {"pending", "completed", "archived"}
VALID_REMINDER_PRIORITIES = {"low", "medium", "high", "urgent"}


class ReminderServiceError(Exception):
    pass


class EmptyReminderTitleError(ReminderServiceError):
    pass


class InvalidReminderStatusError(ReminderServiceError):
    pass


class InvalidReminderPriorityError(ReminderServiceError):
    pass


class InvalidReminderDueAtError(ReminderServiceError):
    pass


class InvalidReminderDateRangeError(ReminderServiceError):
    pass


class ReminderNotFoundError(ReminderServiceError):
    pass


class ReminderSourceNotFoundError(ReminderServiceError):
    pass


class ReminderService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_reminder(
        self,
        title: str,
        due_at: datetime,
        note: str | None = None,
        priority: str = "medium",
        source_message_id: int | None = None,
        source_memory_id: int | None = None,
        reminder_metadata: dict | None = None,
        user_id: int | None = None,
    ) -> Reminder:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_title = self._normalize_required_text(title)
        normalized_note = self._normalize_optional_text(note)
        normalized_priority = self._normalize_priority(priority)
        self._validate_due_at_is_future(due_at)
        normalized_due_at = self._to_utc_naive(due_at)

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=source_message_id,
            source_memory_id=source_memory_id,
        )

        try:
            reminder = Reminder(
                user_id=resolved_user_id,
                title=normalized_title,
                note=normalized_note,
                status="pending",
                priority=normalized_priority,
                due_at=normalized_due_at,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                reminder_metadata=reminder_metadata or {},
            )

            self.db.add(reminder)
            self.db.commit()
            self.db.refresh(reminder)

            return reminder
        except Exception:
            self.db.rollback()
            raise

    def get_reminder(
        self,
        reminder_id: int,
        user_id: int | None = None,
    ) -> Reminder | None:
        return (
            self.db.query(Reminder)
            .filter(
                Reminder.id == reminder_id,
                Reminder.user_id == (user_id or self.settings.default_user_id),
            )
            .first()
        )

    def list_reminders(
        self,
        status: str | None = None,
        priority: str | None = None,
        due_before: datetime | None = None,
        due_after: datetime | None = None,
        include_archived: bool = False,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[Reminder]:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_limit = self._normalize_limit(limit)

        self._validate_due_range(
            due_after=due_after,
            due_before=due_before,
        )

        normalized_due_after = (
            to_utc_naive(due_after, naive_timezone=INDIA_TIMEZONE)
            if due_after is not None
            else None
        )
        normalized_due_before = (
            to_utc_naive(due_before, naive_timezone=INDIA_TIMEZONE)
            if due_before is not None
            else None
        )

        query = self.db.query(Reminder).filter(Reminder.user_id == resolved_user_id)

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(Reminder.status == normalized_status)
        elif not include_archived:
            query = query.filter(Reminder.status != "archived")

        if priority is not None:
            normalized_priority = self._normalize_priority(priority)
            query = query.filter(Reminder.priority == normalized_priority)

        if normalized_due_after is not None:
            query = query.filter(Reminder.due_at >= normalized_due_after)

        if normalized_due_before is not None:
            query = query.filter(Reminder.due_at <= normalized_due_before)

        return (
            query.order_by(
                Reminder.due_at.asc(),
                Reminder.created_at.desc(),
                Reminder.id.desc(),
            )
            .limit(normalized_limit)
            .all()
        )

    def mark_completed(
        self,
        reminder_id: int,
        user_id: int | None = None,
    ) -> Reminder:
        reminder = self._get_required_reminder(
            reminder_id=reminder_id,
            user_id=user_id,
        )

        reminder.status = "completed"
        reminder.completed_at = self._utc_now()
        reminder.archived_at = None

        return self._commit_reminder(reminder)

    def mark_pending(
        self,
        reminder_id: int,
        user_id: int | None = None,
    ) -> Reminder:
        reminder = self._get_required_reminder(
            reminder_id=reminder_id,
            user_id=user_id,
        )

        reminder.status = "pending"
        reminder.completed_at = None
        reminder.archived_at = None

        return self._commit_reminder(reminder)

    def archive_reminder(
        self,
        reminder_id: int,
        user_id: int | None = None,
    ) -> Reminder:
        reminder = self._get_required_reminder(
            reminder_id=reminder_id,
            user_id=user_id,
        )

        reminder.status = "archived"
        reminder.archived_at = self._utc_now()

        return self._commit_reminder(reminder)

    def _commit_reminder(self, reminder: Reminder) -> Reminder:
        try:
            self.db.commit()
            self.db.refresh(reminder)
            return reminder
        except Exception:
            self.db.rollback()
            raise

    def _get_required_reminder(
        self,
        reminder_id: int,
        user_id: int | None = None,
    ) -> Reminder:
        reminder = self.get_reminder(reminder_id=reminder_id, user_id=user_id)

        if reminder is None:
            raise ReminderNotFoundError(f"Reminder not found: {reminder_id}")

        return reminder

    def _normalize_required_text(self, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise EmptyReminderTitleError("Reminder title cannot be empty")

        return normalized

    def _normalize_optional_text(self, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    def _normalize_status(self, status: str) -> str:
        normalized_status = status.strip().lower()

        if normalized_status not in VALID_REMINDER_STATUSES:
            raise InvalidReminderStatusError(f"Invalid reminder status: {status}")

        return normalized_status

    def _normalize_priority(self, priority: str) -> str:
        normalized_priority = priority.strip().lower()

        if normalized_priority not in VALID_REMINDER_PRIORITIES:
            raise InvalidReminderPriorityError(f"Invalid reminder priority: {priority}")

        return normalized_priority

    def _normalize_limit(self, limit: int) -> int:
        if limit < 1:
            return 1

        if limit > 100:
            return 100

        return limit

    def _validate_due_at_is_future(self, due_at: datetime) -> None:
        now = utc_now()
        comparable_due_at = to_utc(
            due_at,
            naive_timezone=INDIA_TIMEZONE,
        )

        if comparable_due_at <= now:
            raise InvalidReminderDueAtError("Reminder due_at must be in the future")

    def _validate_due_range(
        self,
        due_after: datetime | None,
        due_before: datetime | None,
    ) -> None:
        if due_after is None or due_before is None:
            return

        normalized_after = to_utc(
            due_after,
            naive_timezone=INDIA_TIMEZONE,
        )
        normalized_before = to_utc(
            due_before,
            naive_timezone=INDIA_TIMEZONE,
        )

        if normalized_after > normalized_before:
            raise InvalidReminderDateRangeError(
                "Reminder due_after cannot be later than due_before"
            )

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
                raise ReminderSourceNotFoundError(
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
                raise ReminderSourceNotFoundError(
                    f"Source memory not found: {source_memory_id}"
                )

    def _utc_now(self) -> datetime:
        return utc_now_naive()

    def _to_utc_naive(self, value: datetime) -> datetime:
        return to_utc_naive(
            value,
            naive_timezone=INDIA_TIMEZONE,
        )
