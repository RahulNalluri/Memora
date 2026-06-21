from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from backend.app.scheduler.jobs.notification_jobs import deliver_due_notifications_job

logger = logging.getLogger(__name__)

NOTIFICATION_DELIVERY_JOB_ID = "notification_delivery"


def create_scheduler(
    *,
    notification_delivery_interval_seconds: int = 60,
) -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")

    scheduler.add_job(
        deliver_due_notifications_job,
        trigger="interval",
        seconds=max(1, notification_delivery_interval_seconds),
        id=NOTIFICATION_DELIVERY_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )

    return scheduler


def start_scheduler(scheduler: BackgroundScheduler) -> None:
    if scheduler.running:
        logger.info("Scheduler is already running")
        return

    scheduler.start()
    logger.info("Scheduler started")


def shutdown_scheduler(scheduler: BackgroundScheduler) -> None:
    if not scheduler.running:
        logger.info("Scheduler is not running")
        return

    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")