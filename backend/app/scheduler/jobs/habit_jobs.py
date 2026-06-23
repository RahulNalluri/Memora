from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal
from backend.app.services.habit_maintenance import (
    HabitMaintenanceResult,
    HabitMaintenanceService,
)

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
MaintenanceServiceFactory = Callable[..., HabitMaintenanceService]


def run_habit_maintenance_job(
    *,
    session_factory: SessionFactory = SessionLocal,
    maintenance_service_factory: MaintenanceServiceFactory = (
        HabitMaintenanceService
    ),
    execution_time: datetime | None = None,
    user_id: int | None = None,
    batch_size: int = 100,
    max_batches: int = 100,
) -> HabitMaintenanceResult:
    db = session_factory()

    try:
        service = maintenance_service_factory(db=db)
        result = HabitMaintenanceResult()
        cursor: int | None = None
        batches_processed = 0

        while True:
            page = service.process_active_habits(
                execution_time=execution_time,
                user_id=user_id,
                after_habit_id=cursor,
                limit=batch_size,
            )
            result.merge(page)
            batches_processed += 1

            if page.next_cursor is None:
                break

            if page.next_cursor == cursor:
                raise RuntimeError(
                    "Habit maintenance cursor did not advance"
                )

            cursor = page.next_cursor

            if batches_processed >= max(1, max_batches):
                result.next_cursor = cursor

                logger.warning(
                    "Habit maintenance stopped at batch limit",
                    extra={
                        "batches_processed": batches_processed,
                        "next_cursor": cursor,
                    },
                )
                break

        logger.info(
            "Habit maintenance job completed",
            extra={
                "batches_processed": batches_processed,
                "processed_count": result.processed_count,
                "failed_count": result.failed_count,
                "created_count": result.created_count,
                "missed_count": result.missed_count,
                "skipped_count": result.skipped_count,
                "repaired_count": result.repaired_count,
                "refreshed_count": result.refreshed_count,
                "next_cursor": result.next_cursor,
            },
        )

        return result
    except Exception:
        logger.exception("Habit maintenance job failed")
        raise
    finally:
        db.close()