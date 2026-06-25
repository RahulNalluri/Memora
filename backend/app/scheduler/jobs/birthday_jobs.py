from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from backend.app.db.session import SessionLocal
from backend.app.services.birthday_notification import (
    BirthdayNotificationBatchResult,
    BirthdayNotificationService,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class BirthdayNotificationJobResult:
    processed_birthday_ids: list[int] = field(default_factory=list)
    created_notification_ids: list[int] = field(default_factory=list)
    existing_notification_ids: list[int] = field(default_factory=list)
    archived_notification_ids: list[int] = field(default_factory=list)
    failed_birthday_ids: list[int] = field(default_factory=list)
    batches_processed: int = 0
    stopped_at_cursor: int | None = None

    @property
    def processed_count(self) -> int:
        return len(self.processed_birthday_ids)

    @property
    def created_count(self) -> int:
        return len(self.created_notification_ids)

    @property
    def existing_count(self) -> int:
        return len(self.existing_notification_ids)

    @property
    def archived_count(self) -> int:
        return len(self.archived_notification_ids)

    @property
    def failed_count(self) -> int:
        return len(self.failed_birthday_ids)


def run_birthday_notification_job(
    *,
    batch_size: int = 100,
    max_batches: int = 100,
    execution_time: datetime | None = None,
    notification_channel: str = "in_app",
    user_id: int | None = None,
) -> BirthdayNotificationJobResult:
    normalized_batch_size = max(1, min(batch_size, 500))
    normalized_max_batches = max(1, max_batches)
    resolved_execution_time = _normalize_execution_time(execution_time)

    db = SessionLocal()
    result = BirthdayNotificationJobResult()
    cursor: int | None = None

    try:
        service = BirthdayNotificationService(db=db)

        for _ in range(normalized_max_batches):
            batch = service.schedule_all_birthdays(
                execution_time=resolved_execution_time,
                notification_channel=notification_channel,
                limit=normalized_batch_size,
                after_birthday_id=cursor,
                user_id=user_id,
            )

            _merge_batch_result(
                target=result,
                batch=batch,
            )

            result.batches_processed += 1
            cursor = batch.next_cursor

            if cursor is None:
                result.stopped_at_cursor = None
                break

            result.stopped_at_cursor = cursor

        logger.info(
            "Birthday notification job completed",
            extra={
                "batches_processed": result.batches_processed,
                "processed_count": result.processed_count,
                "created_count": result.created_count,
                "existing_count": result.existing_count,
                "archived_count": result.archived_count,
                "failed_count": result.failed_count,
                "stopped_at_cursor": result.stopped_at_cursor,
            },
        )

        return result

    except Exception:
        logger.exception("Birthday notification job failed")
        raise

    finally:
        db.close()


def _merge_batch_result(
    *,
    target: BirthdayNotificationJobResult,
    batch: BirthdayNotificationBatchResult,
) -> None:
    target.processed_birthday_ids.extend(
        batch.processed_birthday_ids
    )
    target.created_notification_ids.extend(
        batch.created_notification_ids
    )
    target.existing_notification_ids.extend(
        batch.existing_notification_ids
    )
    target.archived_notification_ids.extend(
        batch.archived_notification_ids
    )
    target.failed_birthday_ids.extend(
        batch.failed_birthday_ids
    )


def _normalize_execution_time(
    value: datetime | None,
) -> datetime:
    if value is None:
        return datetime.now(UTC)

    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)

    return value.astimezone(UTC)