from datetime import datetime

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.datetime import to_utc_naive, utc_now_naive
from backend.app.db.models import (
    Birthday,
    Habit,
    Memory,
    Message,
    Notification,
    Reminder,
    Task,
)


VALID_NOTIFICATION_STATUSES = {
    "pending",
    "delivered",
    "read",
    "archived",
    "failed",
}
VALID_NOTIFICATION_PRIORITIES = {
    "low",
    "medium",
    "high",
    "urgent",
}
VALID_NOTIFICATION_TYPES = {
    "reminder",
    "task",
    "habit",
    "birthday",
    "daily_briefing",
    "system",
}
VALID_NOTIFICATION_CHANNELS = {
    "in_app",
    "browser",
    "email",
    "whatsapp",
    "system",
}


class NotificationServiceError(Exception):
    pass


class EmptyNotificationTitleError(NotificationServiceError):
    pass


class EmptyNotificationMessageError(NotificationServiceError):
    pass


class InvalidNotificationStatusError(NotificationServiceError):
    pass


class InvalidNotificationPriorityError(NotificationServiceError):
    pass


class InvalidNotificationTypeError(NotificationServiceError):
    pass


class InvalidNotificationChannelError(NotificationServiceError):
    pass


class InvalidNotificationScheduleError(NotificationServiceError):
    pass


class NotificationNotFoundError(NotificationServiceError):
    pass


class NotificationSourceNotFoundError(NotificationServiceError):
    pass


class NotificationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_notification(
        self,
        title: str,
        message: str,
        notification_type: str,
        notification_channel: str = "in_app",
        priority: str = "medium",
        scheduled_for: datetime | None = None,
        expires_at: datetime | None = None,
        recipient: str | None = None,
        source_message_id: int | None = None,
        source_reminder_id: int | None = None,
        source_task_id: int | None = None,
        source_habit_id: int | None = None,
        source_birthday_id: int | None = None,
        source_memory_id: int | None = None,
        notification_metadata: dict | None = None,
        user_id: int | None = None,
    ) -> Notification:
        resolved_user_id = user_id or self.settings.default_user_id

        normalized_title = self._normalize_title(title)
        normalized_message = self._normalize_message(message)
        normalized_type = self._normalize_type(notification_type)
        normalized_channel = self._normalize_channel(
            notification_channel
        )
        normalized_priority = self._normalize_priority(priority)
        normalized_recipient = self._normalize_optional_text(
            recipient
        )
        normalized_scheduled_for = self._normalize_datetime(
            scheduled_for
        )
        normalized_expires_at = self._normalize_datetime(
            expires_at
        )

        self._validate_schedule_window(
            scheduled_for=normalized_scheduled_for,
            expires_at=normalized_expires_at,
        )

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=source_message_id,
            source_reminder_id=source_reminder_id,
            source_task_id=source_task_id,
            source_habit_id=source_habit_id,
            source_birthday_id=source_birthday_id,
            source_memory_id=source_memory_id,
        )

        try:
            notification = Notification(
                user_id=resolved_user_id,
                title=normalized_title,
                message=normalized_message,
                notification_type=normalized_type,
                notification_channel=normalized_channel,
                status="pending",
                priority=normalized_priority,
                scheduled_for=normalized_scheduled_for,
                expires_at=normalized_expires_at,
                recipient=normalized_recipient,
                source_message_id=source_message_id,
                source_reminder_id=source_reminder_id,
                source_task_id=source_task_id,
                source_habit_id=source_habit_id,
                source_birthday_id=source_birthday_id,
                source_memory_id=source_memory_id,
                notification_metadata=notification_metadata or {},
            )

            self.db.add(notification)
            self.db.commit()
            self.db.refresh(notification)

            return notification
        except Exception:
            self.db.rollback()
            raise

    def get_notification(
        self,
        notification_id: int,
        user_id: int | None = None,
    ) -> Notification | None:
        return (
            self.db.query(Notification)
            .filter(
                Notification.id == notification_id,
                Notification.user_id
                == (
                    user_id
                    or self.settings.default_user_id
                ),
            )
            .first()
        )

    def list_notifications(
        self,
        status: str | None = None,
        notification_type: str | None = None,
        notification_channel: str | None = None,
        priority: str | None = None,
        include_archived: bool = False,
        include_expired: bool = False,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[Notification]:
        resolved_user_id = (
            user_id or self.settings.default_user_id
        )
        normalized_limit = self._normalize_limit(limit)

        query = self.db.query(Notification).filter(
            Notification.user_id == resolved_user_id
        )

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(
                Notification.status == normalized_status
            )
        elif not include_archived:
            query = query.filter(
                Notification.status != "archived"
            )

        if notification_type is not None:
            normalized_type = self._normalize_type(
                notification_type
            )
            query = query.filter(
                Notification.notification_type
                == normalized_type
            )

        if notification_channel is not None:
            normalized_channel = self._normalize_channel(
                notification_channel
            )
            query = query.filter(
                Notification.notification_channel
                == normalized_channel
            )

        if priority is not None:
            normalized_priority = self._normalize_priority(
                priority
            )
            query = query.filter(
                Notification.priority == normalized_priority
            )

        if not include_expired:
            now = self._utc_now()
            query = query.filter(
                or_(
                    Notification.expires_at.is_(None),
                    Notification.expires_at > now,
                )
            )

        return (
            query.order_by(
                Notification.scheduled_for.asc().nullsfirst(),
                Notification.created_at.desc(),
                Notification.id.desc(),
            )
            .limit(normalized_limit)
            .all()
        )

    def mark_delivered(
        self,
        notification_id: int,
        user_id: int | None = None,
    ) -> Notification:
        notification = self._get_required_notification(
            notification_id=notification_id,
            user_id=user_id,
        )

        notification.status = "delivered"
        notification.delivered_at = self._utc_now()
        notification.last_attempted_at = (
            notification.delivered_at
        )
        notification.delivery_attempts += 1
        notification.error_message = None
        notification.failed_at = None
        notification.archived_at = None

        return self._commit_notification(notification)

    def mark_read(
        self,
        notification_id: int,
        user_id: int | None = None,
    ) -> Notification:
        notification = self._get_required_notification(
            notification_id=notification_id,
            user_id=user_id,
        )

        now = self._utc_now()
        notification.status = "read"
        notification.read_at = now
        notification.delivered_at = (
            notification.delivered_at or now
        )
        notification.error_message = None
        notification.failed_at = None
        notification.archived_at = None

        return self._commit_notification(notification)

    def mark_failed(
        self,
        notification_id: int,
        error_message: str | None = None,
        user_id: int | None = None,
    ) -> Notification:
        notification = self._get_required_notification(
            notification_id=notification_id,
            user_id=user_id,
        )

        now = self._utc_now()
        notification.status = "failed"
        notification.failed_at = now
        notification.last_attempted_at = now
        notification.delivery_attempts += 1
        notification.error_message = (
            self._normalize_optional_text(error_message)
        )
        notification.archived_at = None

        return self._commit_notification(notification)

    def mark_pending(
        self,
        notification_id: int,
        user_id: int | None = None,
    ) -> Notification:
        notification = self._get_required_notification(
            notification_id=notification_id,
            user_id=user_id,
        )

        notification.status = "pending"
        notification.delivered_at = None
        notification.read_at = None
        notification.failed_at = None
        notification.error_message = None
        notification.archived_at = None

        return self._commit_notification(notification)

    def archive_notification(
        self,
        notification_id: int,
        user_id: int | None = None,
    ) -> Notification:
        notification = self._get_required_notification(
            notification_id=notification_id,
            user_id=user_id,
        )

        notification.status = "archived"
        notification.archived_at = self._utc_now()

        return self._commit_notification(notification)

    def _commit_notification(
        self,
        notification: Notification,
    ) -> Notification:
        try:
            self.db.commit()
            self.db.refresh(notification)
            return notification
        except Exception:
            self.db.rollback()
            raise

    def _get_required_notification(
        self,
        notification_id: int,
        user_id: int | None = None,
    ) -> Notification:
        notification = self.get_notification(
            notification_id=notification_id,
            user_id=user_id,
        )

        if notification is None:
            raise NotificationNotFoundError(
                f"Notification not found: {notification_id}"
            )

        return notification

    def _normalize_title(self, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise EmptyNotificationTitleError(
                "Notification title cannot be empty"
            )

        return normalized

    def _normalize_message(self, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise EmptyNotificationMessageError(
                "Notification message cannot be empty"
            )

        return normalized

    def _normalize_optional_text(
        self,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    def _normalize_status(self, status: str) -> str:
        normalized_status = status.strip().lower()

        if normalized_status not in VALID_NOTIFICATION_STATUSES:
            raise InvalidNotificationStatusError(
                f"Invalid notification status: {status}"
            )

        return normalized_status

    def _normalize_priority(self, priority: str) -> str:
        normalized_priority = priority.strip().lower()

        if normalized_priority not in VALID_NOTIFICATION_PRIORITIES:
            raise InvalidNotificationPriorityError(
                f"Invalid notification priority: {priority}"
            )

        return normalized_priority

    def _normalize_type(
        self,
        notification_type: str,
    ) -> str:
        normalized_type = notification_type.strip().lower()

        if normalized_type not in VALID_NOTIFICATION_TYPES:
            raise InvalidNotificationTypeError(
                f"Invalid notification type: "
                f"{notification_type}"
            )

        return normalized_type

    def _normalize_channel(
        self,
        notification_channel: str,
    ) -> str:
        normalized_channel = (
            notification_channel.strip().lower()
        )

        if normalized_channel not in VALID_NOTIFICATION_CHANNELS:
            raise InvalidNotificationChannelError(
                f"Invalid notification channel: "
                f"{notification_channel}"
            )

        return normalized_channel

    def _normalize_limit(self, limit: int) -> int:
        if limit < 1:
            return 1

        if limit > 100:
            return 100

        return limit

    def _validate_schedule_window(
        self,
        scheduled_for: datetime | None,
        expires_at: datetime | None,
    ) -> None:
        if scheduled_for is None or expires_at is None:
            return

        if expires_at <= scheduled_for:
            raise InvalidNotificationScheduleError(
                "Notification expires_at must be later than "
                "scheduled_for"
            )

    def _ensure_sources_exist(
        self,
        user_id: int,
        source_message_id: int | None,
        source_reminder_id: int | None,
        source_task_id: int | None,
        source_habit_id: int | None,
        source_birthday_id: int | None,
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
                raise NotificationSourceNotFoundError(
                    f"Source message not found: "
                    f"{source_message_id}"
                )

        if source_reminder_id is not None:
            reminder = (
                self.db.query(Reminder)
                .filter(
                    Reminder.id == source_reminder_id,
                    Reminder.user_id == user_id,
                )
                .first()
            )

            if reminder is None:
                raise NotificationSourceNotFoundError(
                    f"Source reminder not found: "
                    f"{source_reminder_id}"
                )

        if source_task_id is not None:
            task = (
                self.db.query(Task)
                .filter(
                    Task.id == source_task_id,
                    Task.user_id == user_id,
                )
                .first()
            )

            if task is None:
                raise NotificationSourceNotFoundError(
                    f"Source task not found: "
                    f"{source_task_id}"
                )

        if source_habit_id is not None:
            habit = (
                self.db.query(Habit)
                .filter(
                    Habit.id == source_habit_id,
                    Habit.user_id == user_id,
                )
                .first()
            )

            if habit is None:
                raise NotificationSourceNotFoundError(
                    f"Source habit not found: "
                    f"{source_habit_id}"
                )

        if source_birthday_id is not None:
            birthday = (
                self.db.query(Birthday)
                .filter(
                    Birthday.id == source_birthday_id,
                    Birthday.user_id == user_id,
                )
                .first()
            )

            if birthday is None:
                raise NotificationSourceNotFoundError(
                    f"Source birthday not found: "
                    f"{source_birthday_id}"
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
                raise NotificationSourceNotFoundError(
                    f"Source memory not found: "
                    f"{source_memory_id}"
                )

    def _utc_now(self) -> datetime:
        return utc_now_naive()

    def _normalize_datetime(
        self,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        return to_utc_naive(value)
