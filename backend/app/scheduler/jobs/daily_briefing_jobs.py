from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.db.session import SessionLocal
from backend.app.services.daily_briefing_orchestrator import (
    DailyBriefingOrchestratorService,
)
from backend.app.services.daily_briefing_preference import (
    DailyBriefingPreferenceService,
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


@dataclass(slots=True)
class DueDailyBriefingsJobResult:
    processed_count: int = 0
    generated_count: int = 0
    reused_count: int = 0
    failed_count: int = 0
    processed_preference_ids: list[int] = field(default_factory=list)
    failed_preference_ids: list[int] = field(default_factory=list)


def run_daily_briefing_job(
    *,
    briefing_date: date | None = None,
    execution_time: datetime | None = None,
    timezone: str = "UTC",
    user_id: int | None = None,
    notification_channel: str = "in_app",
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
            notification_channel=notification_channel,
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


def run_due_daily_briefings_job(
    *,
    execution_time: datetime | None = None,
    batch_size: int = 100,
    max_batches: int = 10,
) -> DueDailyBriefingsJobResult:
    resolved_execution_time = _normalize_execution_time(execution_time)
    normalized_batch_size = max(1, min(batch_size, 1000))
    normalized_max_batches = max(1, max_batches)
    result = DueDailyBriefingsJobResult()
    after_preference_id: int | None = None
    db = SessionLocal()

    try:
        preference_service = DailyBriefingPreferenceService(db=db)
        orchestrator = DailyBriefingOrchestratorService(db=db)

        for _ in range(normalized_max_batches):
            preferences = preference_service.list_due_preferences(
                execution_time=resolved_execution_time,
                after_preference_id=after_preference_id,
                limit=normalized_batch_size,
            )
            if not preferences:
                break

            for preference in preferences:
                after_preference_id = preference.id
                result.processed_count += 1
                result.processed_preference_ids.append(preference.id)

                try:
                    timezone = _timezone(preference.timezone)
                    briefing_date = resolved_execution_time.astimezone(
                        timezone
                    ).date()
                    run_result = orchestrator.generate_daily_briefing(
                        briefing_date=briefing_date,
                        user_id=preference.user_id,
                        timezone=preference.timezone,
                        notification_channel=(
                            preference.notification_channel
                        ),
                        force_regenerate=False,
                    )

                    if run_result.briefing.status != "generated":
                        raise DailyBriefingJobError(
                            "Daily briefing generation did not complete."
                        )

                    preference_service.mark_generated(
                        generated_at=resolved_execution_time,
                        user_id=preference.user_id,
                    )
                    result.generated_count += 1
                    if run_result.reused_existing_briefing:
                        result.reused_count += 1

                except Exception:
                    db.rollback()
                    result.failed_count += 1
                    result.failed_preference_ids.append(preference.id)
                    logger.exception(
                        "Scheduled daily briefing failed for user",
                        extra={
                            "preference_id": preference.id,
                            "user_id": preference.user_id,
                        },
                    )

            if len(preferences) < normalized_batch_size:
                break

        logger.info(
            "Due daily briefings job completed",
            extra={
                "processed_count": result.processed_count,
                "generated_count": result.generated_count,
                "reused_count": result.reused_count,
                "failed_count": result.failed_count,
            },
        )
        return result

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
