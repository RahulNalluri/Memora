from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Notification, Task
from backend.app.services.notification import NotificationService

logger = logging.getLogger(__name__)

TASK_DEADLINE_REMINDER_DAYS = 1


class TaskNotificationServiceError(Exception):
    pass


class TaskNotificationNotFoundError(TaskNotificationServiceError):
    pass


@dataclass(slots=True)
class TaskNotificationResult:
    task_id: int
    created_notification_ids: list[int] = field(default_factory=list)
    existing_notification_ids: list[int] = field(default_factory=list)
    archived_notification_ids: list[int] = field(default_factory=list)
    suppressed: bool = False


@dataclass(slots=True)
class TaskNotificationBatchResult:
    processed_task_ids: list[int] = field(default_factory=list)
    created_notification_ids: list[int] = field(default_factory=list)
    existing_notification_ids: list[int] = field(default_factory=list)
    archived_notification_ids: list[int] = field(default_factory=list)
    failed_task_ids: list[int] = field(default_factory=list)
    next_cursor: int | None = None


class TaskNotificationService:
    def __init__(
        self,
        db: Session,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.notification_service = notification_service or NotificationService(db=db)

    def schedule_deadline_notification(
        self,
        *,
        task_id: int,
        execution_time: datetime | None = None,
        notification_channel: str = "in_app",
        user_id: int | None = None,
    ) -> TaskNotificationResult:
        resolved_user_id = user_id or self.settings.default_user_id
        task = self._get_required_task(
            task_id=task_id,
            user_id=resolved_user_id,
        )
        result = TaskNotificationResult(task_id=task.id)
        now = self._utc_naive(execution_time or datetime.now(UTC))

        if (
            task.due_date is None
            or task.status not in {"pending", "in_progress"}
            or self._utc_naive(task.due_date) <= now
        ):
            result.suppressed = True
            result.archived_notification_ids.extend(
                self.archive_pending_notifications(
                    task_id=task.id,
                    user_id=resolved_user_id,
                )
            )
            return result

        due_at = self._utc_naive(task.due_date)
        one_day_before = due_at - timedelta(
            days=TASK_DEADLINE_REMINDER_DAYS
        )
        scheduled_for = max(
            one_day_before,
            now,
        )

        existing = self._matching_notification(
            task_id=task.id,
            scheduled_for=scheduled_for,
            notification_channel=notification_channel,
            user_id=resolved_user_id,
        )

        result.archived_notification_ids.extend(
            self._archive_outdated_notifications(
                task_id=task.id,
                scheduled_for=scheduled_for,
                notification_channel=notification_channel,
                user_id=resolved_user_id,
            )
        )

        if existing is not None:
            result.existing_notification_ids.append(existing.id)
            return result

        notification = self.notification_service.create_notification(
            title=f"Task deadline approaching: {task.title}",
            message=(
                f'Your task "{task.title}" is due in one day.'
                if scheduled_for == one_day_before
                else f'Your task "{task.title}" is due soon.'
            ),
            notification_type="task",
            notification_channel=notification_channel,
            priority=task.priority,
            scheduled_for=scheduled_for,
            expires_at=due_at,
            source_task_id=task.id,
            notification_metadata={
                "source": "task_deadline_scheduler",
                "task_id": task.id,
                "due_at": due_at.isoformat(),
                "reminder_days_before": TASK_DEADLINE_REMINDER_DAYS,
            },
            user_id=resolved_user_id,
        )
        result.created_notification_ids.append(notification.id)

        logger.info(
            "Task deadline notification scheduled",
            extra={
                "task_id": task.id,
                "notification_id": notification.id,
                "scheduled_for": scheduled_for.isoformat(),
            },
        )
        return result

    def schedule_all_tasks(
        self,
        *,
        execution_time: datetime | None = None,
        notification_channel: str = "in_app",
        limit: int = 100,
        after_task_id: int | None = None,
        user_id: int | None = None,
    ) -> TaskNotificationBatchResult:
        normalized_limit = max(1, min(limit, 500))
        query = (
            self.db.query(Task)
            .filter(
                Task.status.in_({"pending", "in_progress"}),
                Task.due_date.is_not(None),
            )
            .order_by(Task.id.asc())
        )

        if user_id is not None:
            query = query.filter(Task.user_id == user_id)

        if after_task_id is not None:
            query = query.filter(Task.id > after_task_id)

        tasks = query.limit(normalized_limit).all()
        batch = TaskNotificationBatchResult()

        for task in tasks:
            try:
                result = self.schedule_deadline_notification(
                    task_id=task.id,
                    execution_time=execution_time,
                    notification_channel=notification_channel,
                    user_id=task.user_id,
                )
            except Exception:
                logger.exception(
                    "Task deadline notification scheduling failed",
                    extra={"task_id": task.id, "user_id": task.user_id},
                )
                batch.failed_task_ids.append(task.id)
                continue

            batch.processed_task_ids.append(task.id)
            batch.created_notification_ids.extend(result.created_notification_ids)
            batch.existing_notification_ids.extend(result.existing_notification_ids)
            batch.archived_notification_ids.extend(result.archived_notification_ids)

        batch.next_cursor = (
            tasks[-1].id
            if tasks and len(tasks) == normalized_limit
            else None
        )
        return batch

    def archive_pending_notifications(
        self,
        *,
        task_id: int,
        user_id: int | None = None,
    ) -> list[int]:
        resolved_user_id = user_id or self.settings.default_user_id
        notifications = (
            self.db.query(Notification)
            .filter(
                Notification.user_id == resolved_user_id,
                Notification.source_task_id == task_id,
                Notification.notification_type == "task",
                Notification.status == "pending",
            )
            .all()
        )
        archived_ids: list[int] = []

        for notification in notifications:
            archived = self.notification_service.archive_notification(
                notification_id=notification.id,
                user_id=resolved_user_id,
            )
            archived_ids.append(archived.id)

        return archived_ids

    def _archive_outdated_notifications(
        self,
        *,
        task_id: int,
        scheduled_for: datetime,
        notification_channel: str,
        user_id: int,
    ) -> list[int]:
        notifications = (
            self.db.query(Notification)
            .filter(
                Notification.user_id == user_id,
                Notification.source_task_id == task_id,
                Notification.notification_type == "task",
                Notification.notification_channel == notification_channel,
                Notification.status == "pending",
                Notification.scheduled_for != scheduled_for,
            )
            .all()
        )
        archived_ids: list[int] = []

        for notification in notifications:
            archived = self.notification_service.archive_notification(
                notification_id=notification.id,
                user_id=user_id,
            )
            archived_ids.append(archived.id)

        return archived_ids

    def _matching_notification(
        self,
        *,
        task_id: int,
        scheduled_for: datetime,
        notification_channel: str,
        user_id: int,
    ) -> Notification | None:
        return (
            self.db.query(Notification)
            .filter(
                Notification.user_id == user_id,
                Notification.source_task_id == task_id,
                Notification.notification_type == "task",
                Notification.notification_channel == notification_channel,
                Notification.scheduled_for == scheduled_for,
                Notification.status != "archived",
            )
            .first()
        )

    def _get_required_task(self, *, task_id: int, user_id: int) -> Task:
        task = (
            self.db.query(Task)
            .filter(Task.id == task_id, Task.user_id == user_id)
            .first()
        )
        if task is None:
            raise TaskNotificationNotFoundError(f"Task not found: {task_id}")
        return task

    def _utc_naive(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value
        return value.astimezone(UTC).replace(tzinfo=None)
