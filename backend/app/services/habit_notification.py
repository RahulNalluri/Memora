from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Habit, HabitCompletion, Notification
from backend.app.services.habit_period import (
    HabitPeriodService,
    InvalidHabitPeriodDateError,
)
from backend.app.services.notification import NotificationService

logger = logging.getLogger(__name__)


class HabitNotificationServiceError(Exception):
    pass


class HabitNotificationHabitNotFoundError(
    HabitNotificationServiceError
):
    pass


class HabitNotificationTimezoneError(
    HabitNotificationServiceError
):
    pass


class HabitNotificationTimeError(
    HabitNotificationServiceError
):
    pass


@dataclass(slots=True)
class HabitNotificationResult:
    habit_id: int
    created_notification_ids: list[int] = field(
        default_factory=list
    )
    existing_notification_ids: list[int] = field(
        default_factory=list
    )
    archived_notification_ids: list[int] = field(
        default_factory=list
    )
    skipped_past_schedules: int = 0
    suppressed: bool = False

    @property
    def created_count(self) -> int:
        return len(self.created_notification_ids)

    @property
    def existing_count(self) -> int:
        return len(self.existing_notification_ids)

    @property
    def archived_count(self) -> int:
        return len(self.archived_notification_ids)


class HabitNotificationService:
    def __init__(
        self,
        db: Session,
        period_service: HabitPeriodService | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.period_service = period_service or HabitPeriodService()
        self.notification_service = (
            notification_service or NotificationService(db=db)
        )

    def schedule_habit_notifications(
        self,
        *,
        habit_id: int,
        execution_time: datetime | None = None,
        user_id: int | None = None,
    ) -> HabitNotificationResult:
        resolved_user_id = (
            user_id or self.settings.default_user_id
        )
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=resolved_user_id,
        )
        result = HabitNotificationResult(habit_id=habit.id)
        resolved_execution_time = self._normalize_execution_time(
            execution_time
        )

        if habit.status != "active":
            result.suppressed = True
            result.archived_notification_ids.extend(
                self.archive_future_notifications(
                    habit_id=habit.id,
                    after_time=resolved_execution_time,
                    user_id=resolved_user_id,
                )
            )
            return result

        timezone = self._timezone(habit.timezone)
        local_date = resolved_execution_time.astimezone(
            timezone
        ).date()

        try:
            period = self.period_service.calculate_period(
                habit=habit,
                period_date=local_date,
            )
        except InvalidHabitPeriodDateError:
            result.suppressed = True
            return result

        completion = self._find_completion(
            habit=habit,
            period_start=period.start,
            user_id=resolved_user_id,
        )

        if (
            completion is not None
            and completion.status in {
                "completed",
                "missed",
                "skipped",
            }
        ):
            result.suppressed = True
            result.archived_notification_ids.extend(
                self.archive_future_notifications(
                    habit_id=habit.id,
                    after_time=resolved_execution_time,
                    user_id=resolved_user_id,
                )
            )
            return result

        if self.period_service.should_skip_period(
            habit=habit,
            period=period,
        ):
            result.suppressed = True
            result.archived_notification_ids.extend(
                self.archive_future_notifications(
                    habit_id=habit.id,
                    after_time=resolved_execution_time,
                    user_id=resolved_user_id,
                )
            )
            return result

        schedule_dates = self.period_service.fixed_schedule_dates(
            habit=habit,
            period=period,
        )

        if not schedule_dates:
            schedule_dates = self._flexible_schedule_dates(
                habit=habit,
                period_end=period.end,
            )

        reminder_times = [
            self._parse_reminder_time(value)
            for value in habit.reminder_times
        ]

        for schedule_date in schedule_dates:
            for reminder_time in reminder_times:
                scheduled_for = self._scheduled_utc_datetime(
                    schedule_date=schedule_date,
                    reminder_time=reminder_time,
                    timezone=timezone,
                )

                if scheduled_for < resolved_execution_time:
                    result.skipped_past_schedules += 1
                    continue

                existing = self._find_existing_notification(
                    habit=habit,
                    scheduled_for=scheduled_for,
                    user_id=resolved_user_id,
                )

                if existing is not None:
                    result.existing_notification_ids.append(
                        existing.id
                    )
                    continue

                notification = (
                    self.notification_service
                    .create_notification(
                        title=f"{habit.title} reminder",
                        message=(
                            f"Your habit '{habit.title}' is still "
                            "pending."
                        ),
                        notification_type="habit",
                        notification_channel="in_app",
                        priority="medium",
                        scheduled_for=scheduled_for.replace(
                            tzinfo=None
                        ),
                        expires_at=(
                            scheduled_for
                            + timedelta(hours=24)
                        ).replace(tzinfo=None),
                        source_habit_id=habit.id,
                        notification_metadata={
                            "source": "habit_scheduler",
                            "habit_id": habit.id,
                            "period_start": (
                                period.start.isoformat()
                            ),
                            "period_end": (
                                period.end.isoformat()
                            ),
                            "schedule_date": (
                                schedule_date.isoformat()
                            ),
                            "timezone": habit.timezone,
                        },
                        user_id=resolved_user_id,
                    )
                )
                result.created_notification_ids.append(
                    notification.id
                )

        logger.info(
            "Habit notifications scheduled",
            extra={
                "habit_id": habit.id,
                "created_count": result.created_count,
                "existing_count": result.existing_count,
                "archived_count": result.archived_count,
                "skipped_past_schedules": (
                    result.skipped_past_schedules
                ),
                "suppressed": result.suppressed,
            },
        )

        return result

    def archive_future_notifications(
        self,
        *,
        habit_id: int,
        after_time: datetime | None = None,
        user_id: int | None = None,
    ) -> list[int]:
        resolved_user_id = (
            user_id or self.settings.default_user_id
        )
        self._get_required_habit(
            habit_id=habit_id,
            user_id=resolved_user_id,
        )

        resolved_after_time = self._normalize_execution_time(
            after_time
        ).replace(tzinfo=None)

        notifications = (
            self.db.query(Notification)
            .filter(
                Notification.user_id == resolved_user_id,
                Notification.source_habit_id == habit_id,
                Notification.notification_type == "habit",
                Notification.status == "pending",
                Notification.scheduled_for.is_not(None),
                Notification.scheduled_for > resolved_after_time,
            )
            .order_by(Notification.scheduled_for.asc())
            .all()
        )

        archived_ids: list[int] = []

        for notification in notifications:
            archived = (
                self.notification_service
                .archive_notification(
                    notification_id=notification.id,
                    user_id=resolved_user_id,
                )
            )
            archived_ids.append(archived.id)

        if archived_ids:
            logger.info(
                "Future habit notifications archived",
                extra={
                    "habit_id": habit_id,
                    "notification_ids": archived_ids,
                },
            )

        return archived_ids

    def _flexible_schedule_dates(
        self,
        *,
        habit: Habit,
        period_end: date,
    ) -> list[date]:
        if habit.schedule_mode != "flexible":
            return []

        if habit.frequency in {"weekly", "monthly"}:
            return [period_end]

        return []

    def _find_completion(
        self,
        *,
        habit: Habit,
        period_start: date,
        user_id: int,
    ) -> HabitCompletion | None:
        return (
            self.db.query(HabitCompletion)
            .filter(
                HabitCompletion.habit_id == habit.id,
                HabitCompletion.user_id == user_id,
                HabitCompletion.period_start == period_start,
            )
            .first()
        )

    def _find_existing_notification(
        self,
        *,
        habit: Habit,
        scheduled_for: datetime,
        user_id: int,
    ) -> Notification | None:
        return (
            self.db.query(Notification)
            .filter(
                Notification.user_id == user_id,
                Notification.source_habit_id == habit.id,
                Notification.notification_type == "habit",
                Notification.notification_channel == "in_app",
                Notification.scheduled_for
                == scheduled_for.replace(tzinfo=None),
            )
            .first()
        )

    def _get_required_habit(
        self,
        *,
        habit_id: int,
        user_id: int,
    ) -> Habit:
        habit = (
            self.db.query(Habit)
            .filter(
                Habit.id == habit_id,
                Habit.user_id == user_id,
            )
            .first()
        )

        if habit is None:
            raise HabitNotificationHabitNotFoundError(
                f"Habit not found: {habit_id}"
            )

        return habit

    def _parse_reminder_time(
        self,
        value: str | time,
    ) -> time:
        if isinstance(value, time):
            parsed = value
        else:
            try:
                parsed = time.fromisoformat(value)
            except ValueError as error:
                raise HabitNotificationTimeError(
                    f"Invalid habit reminder time: {value}"
                ) from error

        if parsed.tzinfo is not None:
            raise HabitNotificationTimeError(
                "Habit reminder times must not include "
                "timezone offsets"
            )

        return parsed

    def _scheduled_utc_datetime(
        self,
        *,
        schedule_date: date,
        reminder_time: time,
        timezone: ZoneInfo,
    ) -> datetime:
        local_datetime = datetime.combine(
            schedule_date,
            reminder_time,
            tzinfo=timezone,
        )

        return local_datetime.astimezone(UTC)

    def _timezone(
        self,
        timezone_name: str,
    ) -> ZoneInfo:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise HabitNotificationTimezoneError(
                f"Unknown habit timezone: {timezone_name}"
            ) from error

    def _normalize_execution_time(
        self,
        value: datetime | None,
    ) -> datetime:
        if value is None:
            return datetime.now(UTC)

        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)

        return value.astimezone(UTC)