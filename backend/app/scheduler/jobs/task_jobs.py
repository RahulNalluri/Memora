from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from backend.app.db.session import SessionLocal
from backend.app.services.task_notification import TaskNotificationService

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TaskNotificationJobResult:
    processed_task_ids: list[int] = field(default_factory=list)
    created_notification_ids: list[int] = field(default_factory=list)
    existing_notification_ids: list[int] = field(default_factory=list)
    archived_notification_ids: list[int] = field(default_factory=list)
    failed_task_ids: list[int] = field(default_factory=list)
    batches_processed: int = 0
    stopped_at_cursor: int | None = None


def run_task_notification_job(
    *,
    batch_size: int = 100,
    max_batches: int = 100,
    execution_time: datetime | None = None,
    notification_channel: str = "in_app",
    user_id: int | None = None,
) -> TaskNotificationJobResult:
    db = SessionLocal()
    result = TaskNotificationJobResult()
    cursor: int | None = None
    resolved_time = _normalize_execution_time(execution_time)

    try:
        service = TaskNotificationService(db=db)

        for _ in range(max(1, max_batches)):
            batch = service.schedule_all_tasks(
                execution_time=resolved_time,
                notification_channel=notification_channel,
                limit=max(1, min(batch_size, 500)),
                after_task_id=cursor,
                user_id=user_id,
            )
            result.processed_task_ids.extend(batch.processed_task_ids)
            result.created_notification_ids.extend(batch.created_notification_ids)
            result.existing_notification_ids.extend(batch.existing_notification_ids)
            result.archived_notification_ids.extend(batch.archived_notification_ids)
            result.failed_task_ids.extend(batch.failed_task_ids)
            result.batches_processed += 1
            cursor = batch.next_cursor

            if cursor is None:
                result.stopped_at_cursor = None
                break

            result.stopped_at_cursor = cursor

        logger.info(
            "Task notification job completed",
            extra={
                "processed_count": len(result.processed_task_ids),
                "created_count": len(result.created_notification_ids),
                "failed_count": len(result.failed_task_ids),
                "batches_processed": result.batches_processed,
            },
        )
        return result
    except Exception:
        logger.exception("Task notification job failed")
        raise
    finally:
        db.close()


def _normalize_execution_time(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
