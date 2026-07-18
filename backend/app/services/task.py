import logging
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.datetime import to_utc_naive, utc_now_naive
from backend.app.db.models import Memory, Message, Task
from backend.app.services.task_notification import TaskNotificationService

logger = logging.getLogger(__name__)


VALID_TASK_STATUSES = {"pending", "in_progress", "completed", "archived"}
VALID_TASK_PRIORITIES = {"low", "medium", "high", "urgent"}


class TaskServiceError(Exception):
    pass


class EmptyTaskTitleError(TaskServiceError):
    pass


class InvalidTaskStatusError(TaskServiceError):
    pass


class InvalidTaskPriorityError(TaskServiceError):
    pass


class TaskNotFoundError(TaskServiceError):
    pass


class TaskSourceNotFoundError(TaskServiceError):
    pass


class TaskService:
    def __init__(
        self,
        db: Session,
        task_notification_service: TaskNotificationService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.task_notification_service = (
            task_notification_service
            or TaskNotificationService(db=db)
        )

    def create_task(
        self,
        title: str,
        description: str | None = None,
        priority: str = "medium",
        due_date: datetime | None = None,
        category: str | None = None,
        source_message_id: int | None = None,
        source_memory_id: int | None = None,
        task_metadata: dict | None = None,
        user_id: int | None = None,
    ) -> Task:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_title = self._normalize_required_text(title)
        normalized_priority = self._normalize_priority(priority)

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=source_message_id,
            source_memory_id=source_memory_id,
        )

        try:
            task = Task(
                user_id=resolved_user_id,
                title=normalized_title,
                description=self._normalize_optional_text(description),
                status="pending",
                priority=normalized_priority,
                due_date=self._to_utc_naive(due_date),
                category=self._normalize_optional_text(category),
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                task_metadata=task_metadata or {},
            )

            self.db.add(task)
            self.db.commit()
            self.db.refresh(task)

            self._schedule_deadline_notification(task)

            return task
        except Exception:
            self.db.rollback()
            raise

    def get_task(
        self,
        task_id: int,
        user_id: int | None = None,
    ) -> Task | None:
        return (
            self.db.query(Task)
            .filter(
                Task.id == task_id,
                Task.user_id == (user_id or self.settings.default_user_id),
            )
            .first()
        )

    def list_tasks(
        self,
        status: str | None = None,
        include_archived: bool = False,
        user_id: int | None = None,
    ) -> list[Task]:
        resolved_user_id = user_id or self.settings.default_user_id

        query = self.db.query(Task).filter(Task.user_id == resolved_user_id)

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(Task.status == normalized_status)
        elif not include_archived:
            query = query.filter(Task.status != "archived")

        return query.order_by(Task.created_at.desc(), Task.id.desc()).all()

    def mark_completed(
        self,
        task_id: int,
        user_id: int | None = None,
    ) -> Task:
        task = self._get_required_task(task_id=task_id, user_id=user_id)

        task.status = "completed"
        task.completed_at = self._utc_now()
        task.archived_at = None

        completed = self._commit_task(task)
        self._archive_deadline_notifications(completed)
        return completed

    def mark_pending(
        self,
        task_id: int,
        user_id: int | None = None,
    ) -> Task:
        task = self._get_required_task(task_id=task_id, user_id=user_id)

        task.status = "pending"
        task.completed_at = None
        task.archived_at = None

        pending = self._commit_task(task)
        self._schedule_deadline_notification(pending)
        return pending

    def archive_task(
        self,
        task_id: int,
        user_id: int | None = None,
    ) -> Task:
        task = self._get_required_task(task_id=task_id, user_id=user_id)

        task.status = "archived"
        task.archived_at = self._utc_now()

        archived = self._commit_task(task)
        self._archive_deadline_notifications(archived)
        return archived

    def _schedule_deadline_notification(self, task: Task) -> None:
        if task.due_date is None:
            return

        try:
            self.task_notification_service.schedule_deadline_notification(
                task_id=task.id,
                user_id=task.user_id,
            )
        except Exception:
            logger.exception(
                "Failed to schedule task deadline notification",
                extra={"task_id": task.id, "user_id": task.user_id},
            )

    def _archive_deadline_notifications(self, task: Task) -> None:
        try:
            self.task_notification_service.archive_pending_notifications(
                task_id=task.id,
                user_id=task.user_id,
            )
        except Exception:
            logger.exception(
                "Failed to archive task deadline notifications",
                extra={"task_id": task.id, "user_id": task.user_id},
            )

    def _commit_task(self, task: Task) -> Task:
        try:
            self.db.commit()
            self.db.refresh(task)
            return task
        except Exception:
            self.db.rollback()
            raise

    def _get_required_task(
        self,
        task_id: int,
        user_id: int | None = None,
    ) -> Task:
        task = self.get_task(task_id=task_id, user_id=user_id)

        if task is None:
            raise TaskNotFoundError(f"Task not found: {task_id}")

        return task

    def _normalize_required_text(self, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise EmptyTaskTitleError("Task title cannot be empty")

        return normalized

    def _normalize_optional_text(self, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    def _normalize_status(self, status: str) -> str:
        normalized_status = status.strip().lower()

        if normalized_status not in VALID_TASK_STATUSES:
            raise InvalidTaskStatusError(f"Invalid task status: {status}")

        return normalized_status

    def _normalize_priority(self, priority: str) -> str:
        normalized_priority = priority.strip().lower()

        if normalized_priority not in VALID_TASK_PRIORITIES:
            raise InvalidTaskPriorityError(f"Invalid task priority: {priority}")

        return normalized_priority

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
                raise TaskSourceNotFoundError(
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
                raise TaskSourceNotFoundError(
                    f"Source memory not found: {source_memory_id}"
                )

    def _utc_now(self) -> datetime:
        return utc_now_naive()

    def _to_utc_naive(
        self,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        return to_utc_naive(value)
