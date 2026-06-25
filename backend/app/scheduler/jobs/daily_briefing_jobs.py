from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.db.session import SessionLocal
from backend.app.services.daily_briefing_orchestrator import (
    DailyBriefingOrchestratorService,
)

logger = logging.getLogger(__name__)


class DailyBriefingJobError(Exception):
    pass


class InvalidDailyBriefingJobTimezoneError(DailyBriefingJobError):
    pass


@dataclass(slots=True)
class DailyBriefingJobResult:
    briefing_id: int
    user_id: int
    briefing_date: date
    status: str
    notification_id: int | None
    created_new_briefing: bool
    reused_existing_briefing: bool


def run_daily_briefing_job(
    *,
    briefing_date: date | None = None,
    execution_time: datetime | None = None,
    timezone: str = "UTC",
    user_id: int | None = None,
    force_regenerate: bool = False,
) -> DailyBriefingJobResult:
    resolved_execution_time = _normalize_execution_time(execution_time)
    resolved_timezone = _timezone(timezone)
    resolved_briefing_date = (
        briefing_date
        or resolved_execution_time.astimezone(resolved_timezone).date()
    )

    db = SessionLocal()

    try:
        service = DailyBriefingOrchestratorService(db=db)
        result = service.generate_daily_briefing(
            briefing_date=resolved_briefing_date,
            user_id=user_id,
            timezone=timezone,
            force_regenerate=force_regenerate,
        )

        job_result = DailyBriefingJobResult(
            briefing_id=result.briefing.id,
            user_id=result.briefing.user_id,
            briefing_date=result.briefing.briefing_date,
            status=result.briefing.status,
            notification_id=(
                result.notification.id
                if result.notification is not None
                else None
            ),
            created_new_briefing=result.created_new_briefing,
            reused_existing_briefing=result.reused_existing_briefing,
        )

        logger.info(
            "Daily briefing job completed",
            extra={
                "briefing_id": job_result.briefing_id,
                "user_id": job_result.user_id,
                "briefing_date": job_result.briefing_date.isoformat(),
                "status": job_result.status,
                "notification_id": job_result.notification_id,
                "created_new_briefing": job_result.created_new_briefing,
                "reused_existing_briefing": (
                    job_result.reused_existing_briefing
                ),
                "timezone": timezone,
            },
        )

        return job_result

    except Exception:
        logger.exception("Daily briefing job failed")
        raise

    finally:
        db.close()


def _normalize_execution_time(
    value: datetime | None,
) -> datetime:
    if value is None:
        return datetime.now(UTC)

    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)

    return value.astimezone(UTC)


def _timezone(
    timezone_name: str,
) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise InvalidDailyBriefingJobTimezoneError(
            f"Unknown daily briefing timezone: {timezone_name}"
        ) from error