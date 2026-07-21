from __future__ import annotations

import logging
from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler

from backend.app.scheduler.jobs.birthday_jobs import (
    run_birthday_notification_job,
)
from backend.app.scheduler.jobs.daily_briefing_jobs import (
    run_due_daily_briefings_job,
)
from backend.app.scheduler.jobs.habit_jobs import (
    run_habit_maintenance_job,
)
from backend.app.scheduler.jobs.notification_jobs import (
    deliver_due_notifications_job,
)
from backend.app.scheduler.jobs.task_jobs import (
    run_task_notification_job,
)

logger = logging.getLogger(__name__)

NOTIFICATION_DELIVERY_JOB_ID = "notification_delivery"
HABIT_MAINTENANCE_JOB_ID = "habit_maintenance"
BIRTHDAY_NOTIFICATION_JOB_ID = "birthday_notification"
DAILY_BRIEFING_JOB_ID = "daily_briefing"
TASK_NOTIFICATION_JOB_ID = "task_notification"


def create_scheduler(
    *,
    notification_delivery_interval_seconds: int = 60,
    habit_maintenance_interval_minutes: int = 60,
    habit_maintenance_batch_size: int = 100,
    habit_maintenance_max_batches: int = 100,
    birthday_notification_interval_minutes: int = 60,
    birthday_notification_batch_size: int = 100,
    birthday_notification_max_batches: int = 100,
    task_notification_interval_minutes: int = 60,
    task_notification_batch_size: int = 100,
    task_notification_max_batches: int = 100,
    daily_briefing_interval_minutes: int = 1,
    daily_briefing_batch_size: int = 100,
    daily_briefing_max_batches: int = 10,
) -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")

    scheduler.add_job(
        deliver_due_notifications_job,
        trigger="interval",
        seconds=max(
            1,
            notification_delivery_interval_seconds,
        ),
        id=NOTIFICATION_DELIVERY_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )

    scheduler.add_job(
        run_habit_maintenance_job,
        trigger="interval",
        minutes=max(
            1,
            habit_maintenance_interval_minutes,
        ),
        id=HABIT_MAINTENANCE_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        next_run_time=datetime.now(UTC),
        kwargs={
            "batch_size": max(
                1,
                habit_maintenance_batch_size,
            ),
            "max_batches": max(
                1,
                habit_maintenance_max_batches,
            ),
        },
    )

    scheduler.add_job(
        run_birthday_notification_job,
        trigger="interval",
        minutes=max(
            1,
            birthday_notification_interval_minutes,
        ),
        id=BIRTHDAY_NOTIFICATION_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        next_run_time=datetime.now(UTC),
        kwargs={
            "batch_size": max(
                1,
                birthday_notification_batch_size,
            ),
            "max_batches": max(
                1,
                birthday_notification_max_batches,
            ),
        },
    )

    scheduler.add_job(
        run_task_notification_job,
        trigger="interval",
        minutes=max(1, task_notification_interval_minutes),
        id=TASK_NOTIFICATION_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        next_run_time=datetime.now(UTC),
        kwargs={
            "batch_size": max(1, task_notification_batch_size),
            "max_batches": max(1, task_notification_max_batches),
        },
    )

    scheduler.add_job(
        run_due_daily_briefings_job,
        trigger="interval",
        minutes=max(1, daily_briefing_interval_minutes),
        id=DAILY_BRIEFING_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        next_run_time=datetime.now(UTC),
        kwargs={
            "batch_size": max(1, daily_briefing_batch_size),
            "max_batches": max(1, daily_briefing_max_batches),
        },
    )

    return scheduler


def start_scheduler(
    scheduler: BackgroundScheduler,
) -> None:
    if scheduler.running:
        logger.info("Scheduler is already running")
        return

    scheduler.start()
    logger.info("Scheduler started")


def shutdown_scheduler(
    scheduler: BackgroundScheduler,
) -> None:
    if not scheduler.running:
        logger.info("Scheduler is not running")
        return

    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")
