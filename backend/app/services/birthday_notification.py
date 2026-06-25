from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Birthday, Notification
from backend.app.services.birthday_occurrence import (
    BirthdayOccurrenceService,
    BirthdayOccurrenceServiceError,
)
from backend.app.services.notification import NotificationService

logger = logging.getLogger(__name__)


class BirthdayNotificationServiceError(Exception):
    pass


class BirthdayNotificationNotFoundError(BirthdayNotificationServiceError):
    pass


class BirthdayNotificationTimezoneError(BirthdayNotificationServiceError):
    pass


class BirthdayNotificationScheduleError(BirthdayNotificationServiceError):
    pass


@dataclass(slots=True)
class BirthdayNotificationResult:
    birthday_id: int
    created_notification_ids: list[int] = field(default_factory=list)
    existing_notification_ids: list[int] = field(default_factory=list)
    archived_notification_ids: list[int] = field(default_factory=list)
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


@dataclass(slots=True)
class BirthdayNotificationBatchResult:
    processed_birthday_ids: list[int] = field(default_factory=list)
    created_notification_ids: list[int] = field(default_factory=list)
    existing_notification_ids: list[int] = field(default_factory=list)
    archived_notification_ids: list[int] = field(default_factory=list)
    failed_birthday_ids: list[int] = field(default_factory=list)
    next_cursor: int | None = None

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


class BirthdayNotificationService:
    def __init__(
        self,
        db: Session,
        occurrence_service: BirthdayOccurrenceService | None = None,
        notification_service: NotificationService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.occurrence_service = occurrence_service or BirthdayOccurrenceService()
        self.notification_service = notification_service or NotificationService(db=db)

    def schedule_birthday_notifications(
        self,
        *,
        birthday_id: int,
        execution_time: datetime | None = None,
        notification_channel: str = "in_app",
        user_id: int | None = None,
    ) -> BirthdayNotificationResult:
        resolved_user_id = user_id or self.settings.default_user_id
        birthday = self._get_required_birthday(
            birthday_id=birthday_id,
            user_id=resolved_user_id,
        )

        return self._schedule_for_birthday(
            birthday=birthday,
            execution_time=execution_time,
            notification_channel=notification_channel,
            user_id=resolved_user_id,
        )

    def schedule_all_birthdays(
        self,
        *,
        execution_time: datetime | None = None,
        notification_channel: str = "in_app",
        limit: int = 100,
        after_birthday_id: int | None = None,
        user_id: int | None = None,
    ) -> BirthdayNotificationBatchResult:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_limit = self._normalize_limit(limit)

        query = (
            self.db.query(Birthday)
            .filter(
                Birthday.user_id == resolved_user_id,
                Birthday.status == "active",
            )
            .order_by(Birthday.id.asc())
        )

        if after_birthday_id is not None:
            query = query.filter(Birthday.id > after_birthday_id)

        birthdays = query.limit(normalized_limit).all()
        batch = BirthdayNotificationBatchResult()

        for birthday in birthdays:
            try:
                result = self._schedule_for_birthday(
                    birthday=birthday,
                    execution_time=execution_time,
                    notification_channel=notification_channel,
                    user_id=resolved_user_id,
                )
            except BirthdayNotificationServiceError:
                logger.exception(
                    "Birthday notification scheduling failed",
                    extra={
                        "birthday_id": birthday.id,
                        "user_id": resolved_user_id,
                    },
                )
                batch.failed_birthday_ids.append(birthday.id)
                continue

            batch.processed_birthday_ids.append(birthday.id)
            batch.created_notification_ids.extend(result.created_notification_ids)
            batch.existing_notification_ids.extend(result.existing_notification_ids)
            batch.archived_notification_ids.extend(result.archived_notification_ids)

        batch.next_cursor = (
            birthdays[-1].id
            if len(birthdays) == normalized_limit and birthdays
            else None
        )

        return batch

    def archive_future_notifications(
        self,
        *,
        birthday_id: int,
        after_time: datetime | None = None,
        notification_channel: str | None = None,
        user_id: int | None = None,
    ) -> list[int]:
        resolved_user_id = user_id or self.settings.default_user_id
        self._get_required_birthday(
            birthday_id=birthday_id,
            user_id=resolved_user_id,
        )

        resolved_after_time = self._normalize_execution_time(
            after_time
        ).replace(tzinfo=None)

        query = self.db.query(Notification).filter(
            Notification.user_id == resolved_user_id,
            Notification.source_birthday_id == birthday_id,
            Notification.notification_type == "birthday",
            Notification.status == "pending",
            Notification.scheduled_for.is_not(None),
            Notification.scheduled_for > resolved_after_time,
        )

        if notification_channel is not None:
            query = query.filter(
                Notification.notification_channel == notification_channel
            )

        notifications = query.order_by(Notification.scheduled_for.asc()).all()
        archived_ids: list[int] = []

        for notification in notifications:
            archived = self.notification_service.archive_notification(
                notification_id=notification.id,
                user_id=resolved_user_id,
            )
            archived_ids.append(archived.id)

        return archived_ids

    def _schedule_for_birthday(
        self,
        *,
        birthday: Birthday,
        execution_time: datetime | None,
        notification_channel: str,
        user_id: int,
    ) -> BirthdayNotificationResult:
        result = BirthdayNotificationResult(birthday_id=birthday.id)
        resolved_execution_time = self._normalize_execution_time(execution_time)

        if birthday.status != "active":
            result.suppressed = True
            result.archived_notification_ids.extend(
                self.archive_future_notifications(
                    birthday_id=birthday.id,
                    after_time=resolved_execution_time,
                    notification_channel=notification_channel,
                    user_id=user_id,
                )
            )
            return result

        timezone = self._timezone(birthday.timezone)
        local_date = resolved_execution_time.astimezone(timezone).date()

        try:
            occurrence = self.occurrence_service.calculate(
                birth_month=birthday.birth_month,
                birth_day=birthday.birth_day,
                birth_year=birthday.birth_year,
                as_of_date=local_date,
                leap_day_policy=birthday.leap_day_policy,
            )
        except BirthdayOccurrenceServiceError as error:
            raise BirthdayNotificationScheduleError(str(error)) from error

        reminder_days = self._normalize_reminder_days(
            birthday.reminder_days_before
        )
        reminder_time = self._normalize_reminder_time(birthday.reminder_time)

        planned_schedules: list[tuple[int, datetime]] = []

        for days_before in reminder_days:
            reminder_date = occurrence.next_occurrence - timedelta(
                days=days_before
            )
            scheduled_for = self._scheduled_utc_datetime(
                reminder_date=reminder_date,
                reminder_time=reminder_time,
                timezone=timezone,
            )

            if scheduled_for < resolved_execution_time:
                result.skipped_past_schedules += 1
                continue

            planned_schedules.append((days_before, scheduled_for))

        existing_by_schedule = self._existing_notifications_by_schedule(
            birthday_id=birthday.id,
            scheduled_times=[
                scheduled_for for _, scheduled_for in planned_schedules
            ],
            notification_channel=notification_channel,
            user_id=user_id,
        )

        for days_before, scheduled_for in planned_schedules:
            existing = existing_by_schedule.get(
                scheduled_for.replace(tzinfo=None)
            )

            if existing is not None:
                result.existing_notification_ids.append(existing.id)
                continue

            notification = self.notification_service.create_notification(
                title=f"{birthday.name}'s birthday reminder",
                message=self._notification_message(
                    birthday=birthday,
                    birthday_date=occurrence.next_occurrence,
                    days_before=days_before,
                    turning_age=occurrence.turning_age,
                ),
                notification_type="birthday",
                notification_channel=notification_channel,
                priority=self._notification_priority(days_before),
                scheduled_for=scheduled_for.replace(tzinfo=None),
                expires_at=(
                    datetime.combine(
                        occurrence.next_occurrence + timedelta(days=1),
                        time(0, 0),
                        tzinfo=timezone,
                    )
                    .astimezone(UTC)
                    .replace(tzinfo=None)
                ),
                source_birthday_id=birthday.id,
                notification_metadata={
                    "source": "birthday_scheduler",
                    "birthday_id": birthday.id,
                    "birthday_date": occurrence.next_occurrence.isoformat(),
                    "occurrence_year": occurrence.next_occurrence.year,
                    "days_before": days_before,
                    "timezone": birthday.timezone,
                    "turning_age": occurrence.turning_age,
                },
                user_id=user_id,
            )
            result.created_notification_ids.append(notification.id)

        logger.info(
            "Birthday notifications scheduled",
            extra={
                "birthday_id": birthday.id,
                "created_count": result.created_count,
                "existing_count": result.existing_count,
                "archived_count": result.archived_count,
                "skipped_past_schedules": result.skipped_past_schedules,
                "suppressed": result.suppressed,
            },
        )

        return result

    def _existing_notifications_by_schedule(
        self,
        *,
        birthday_id: int,
        scheduled_times: list[datetime],
        notification_channel: str,
        user_id: int,
    ) -> dict[datetime, Notification]:
        if not scheduled_times:
            return {}

        naive_schedules = [
            scheduled_for.replace(tzinfo=None)
            for scheduled_for in scheduled_times
        ]

        notifications = (
            self.db.query(Notification)
            .filter(
                Notification.user_id == user_id,
                Notification.source_birthday_id == birthday_id,
                Notification.notification_type == "birthday",
                Notification.notification_channel == notification_channel,
                Notification.scheduled_for.in_(naive_schedules),
            )
            .all()
        )

        return {
            notification.scheduled_for: notification
            for notification in notifications
            if notification.scheduled_for is not None
        }

    def _get_required_birthday(
        self,
        *,
        birthday_id: int,
        user_id: int,
    ) -> Birthday:
        birthday = (
            self.db.query(Birthday)
            .filter(
                Birthday.id == birthday_id,
                Birthday.user_id == user_id,
            )
            .first()
        )

        if birthday is None:
            raise BirthdayNotificationNotFoundError(
                f"Birthday not found: {birthday_id}"
            )

        return birthday

    def _notification_message(
        self,
        *,
        birthday: Birthday,
        birthday_date: date,
        days_before: int,
        turning_age: int | None,
    ) -> str:
        age_text = (
            f" They are turning {turning_age}."
            if turning_age is not None
            else ""
        )

        if days_before == 0:
            return f"Today is {birthday.name}'s birthday.{age_text}"

        if days_before == 1:
            return f"{birthday.name}'s birthday is tomorrow.{age_text}"

        return (
            f"{birthday.name}'s birthday is in {days_before} days "
            f"on {birthday_date.isoformat()}.{age_text}"
        )

    def _notification_priority(self, days_before: int) -> str:
        if days_before == 0:
            return "high"

        if days_before == 1:
            return "medium"

        return "low"

    def _normalize_reminder_days(
        self,
        value: list[int] | None,
    ) -> list[int]:
        if not value:
            return []

        return sorted({int(item) for item in value}, reverse=True)

    def _normalize_reminder_time(self, value: time) -> time:
        if value.tzinfo is not None:
            raise BirthdayNotificationScheduleError(
                "Birthday reminder_time must not include timezone offsets"
            )

        return value

    def _scheduled_utc_datetime(
        self,
        *,
        reminder_date: date,
        reminder_time: time,
        timezone: ZoneInfo,
    ) -> datetime:
        local_datetime = datetime.combine(
            reminder_date,
            reminder_time,
            tzinfo=timezone,
        )

        return local_datetime.astimezone(UTC)

    def _timezone(self, timezone_name: str) -> ZoneInfo:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise BirthdayNotificationTimezoneError(
                f"Unknown birthday timezone: {timezone_name}"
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

    def _normalize_limit(self, value: int) -> int:
        if value < 1:
            return 1

        if value > 500:
            return 500

        return value