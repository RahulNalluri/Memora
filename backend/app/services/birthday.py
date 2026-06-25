from __future__ import annotations

import logging
import unicodedata
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Birthday, Memory, Message
from backend.app.schemas.birthday import (
    BirthdayCreateRequest,
    BirthdayEditRequest,
    BirthdayRead,
    BirthdayUpcomingRead,
)
from backend.app.services.birthday_notification import (
    BirthdayNotificationService,
)
from backend.app.services.birthday_occurrence import (
    BirthdayOccurrenceService,
    BirthdayOccurrenceServiceError,
)

logger = logging.getLogger(__name__)

VALID_BIRTHDAY_STATUSES = {
    "active",
    "archived",
}


class BirthdayServiceError(Exception):
    pass


class InvalidBirthdayDataError(BirthdayServiceError):
    pass


class InvalidBirthdayStatusError(BirthdayServiceError):
    pass


class BirthdayNotFoundError(BirthdayServiceError):
    pass


class BirthdaySourceNotFoundError(BirthdayServiceError):
    pass


class DuplicateBirthdayError(BirthdayServiceError):
    pass


class InvalidBirthdayStateTransitionError(BirthdayServiceError):
    pass


class BirthdayService:
    def __init__(
        self,
        db: Session,
        occurrence_service: BirthdayOccurrenceService | None = None,
        birthday_notification_service: (
            BirthdayNotificationService | None
        ) = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.occurrence_service = (
            occurrence_service or BirthdayOccurrenceService()
        )
        self.birthday_notification_service = (
            birthday_notification_service
            or BirthdayNotificationService(db=db)
        )

    def create_birthday(
        self,
        *,
        name: str,
        birth_month: int,
        birth_day: int,
        birth_year: int | None = None,
        relationship: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        notes: str | None = None,
        timezone: str = "UTC",
        reminder_days_before: list[int] | None = None,
        reminder_time: time = time(9, 0),
        leap_day_policy: str = "february_28",
        source_message_id: int | None = None,
        source_memory_id: int | None = None,
        birthday_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> Birthday:
        resolved_user_id = user_id or self.settings.default_user_id

        try:
            request = BirthdayCreateRequest(
                name=name,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_year=birth_year,
                relationship=relationship,
                email=email,
                phone=phone,
                notes=notes,
                timezone=timezone,
                reminder_days_before=(
                    reminder_days_before
                    if reminder_days_before is not None
                    else [7, 1, 0]
                ),
                reminder_time=reminder_time,
                leap_day_policy=leap_day_policy,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                birthday_metadata=birthday_metadata,
            )
        except ValidationError as error:
            raise InvalidBirthdayDataError(
                f"Invalid birthday data: {error}"
            ) from error

        local_today = self._local_today(request.timezone)

        try:
            self.occurrence_service.calculate(
                birth_month=request.birth_month,
                birth_day=request.birth_day,
                birth_year=request.birth_year,
                as_of_date=local_today,
                leap_day_policy=request.leap_day_policy,
            )
        except BirthdayOccurrenceServiceError as error:
            raise InvalidBirthdayDataError(str(error)) from error

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
        )

        normalized_name = self._normalize_name_key(request.name)

        if (
            self._find_duplicate(
                user_id=resolved_user_id,
                normalized_name=normalized_name,
                birth_month=request.birth_month,
                birth_day=request.birth_day,
            )
            is not None
        ):
            raise DuplicateBirthdayError(
                "A birthday with the same name and date already exists."
            )

        birthday = Birthday(
            user_id=resolved_user_id,
            name=request.name,
            normalized_name=normalized_name,
            birth_month=request.birth_month,
            birth_day=request.birth_day,
            birth_year=request.birth_year,
            relationship=request.relationship,
            email=request.email,
            phone=request.phone,
            notes=request.notes,
            status="active",
            timezone=request.timezone,
            reminder_days_before=list(request.reminder_days_before),
            reminder_time=request.reminder_time,
            leap_day_policy=request.leap_day_policy,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            birthday_metadata=dict(request.birthday_metadata or {}),
        )

        try:
            self.db.add(birthday)
            self.db.commit()
            self.db.refresh(birthday)

            self.birthday_notification_service.schedule_birthday_notifications(
                birthday_id=birthday.id,
                user_id=resolved_user_id,
            )

            logger.info(
                "Birthday created",
                extra={
                    "birthday_id": birthday.id,
                    "user_id": resolved_user_id,
                    "birth_month": birthday.birth_month,
                    "birth_day": birthday.birth_day,
                },
            )

            return birthday

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_error(error):
                raise DuplicateBirthdayError(
                    "A birthday with the same name and date already exists."
                ) from error

            raise InvalidBirthdayDataError(
                "Birthday could not be saved because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def get_birthday(
        self,
        *,
        birthday_id: int,
        user_id: int | None = None,
    ) -> Birthday | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(Birthday)
            .filter(
                Birthday.id == birthday_id,
                Birthday.user_id == resolved_user_id,
            )
            .first()
        )

    def update_birthday(
        self,
        *,
        birthday_id: int,
        request: BirthdayEditRequest,
        user_id: int | None = None,
    ) -> Birthday:
        birthday = self._get_required_birthday(
            birthday_id=birthday_id,
            user_id=user_id,
        )
        updates = request.model_dump(exclude_unset=True)

        merged_data = {
            "name": updates.get("name", birthday.name),
            "birth_month": updates.get(
                "birth_month",
                birthday.birth_month,
            ),
            "birth_day": updates.get(
                "birth_day",
                birthday.birth_day,
            ),
            "birth_year": (
                updates["birth_year"]
                if "birth_year" in updates
                else birthday.birth_year
            ),
            "relationship": (
                updates["relationship"]
                if "relationship" in updates
                else birthday.relationship
            ),
            "email": (
                updates["email"]
                if "email" in updates
                else birthday.email
            ),
            "phone": (
                updates["phone"]
                if "phone" in updates
                else birthday.phone
            ),
            "notes": (
                updates["notes"]
                if "notes" in updates
                else birthday.notes
            ),
            "timezone": updates.get("timezone", birthday.timezone),
            "reminder_days_before": updates.get(
                "reminder_days_before",
                birthday.reminder_days_before,
            ),
            "reminder_time": updates.get(
                "reminder_time",
                birthday.reminder_time,
            ),
            "leap_day_policy": updates.get(
                "leap_day_policy",
                birthday.leap_day_policy,
            ),
            "birthday_metadata": (
                updates["birthday_metadata"]
                if "birthday_metadata" in updates
                else birthday.birthday_metadata
            ),
            "source_message_id": birthday.source_message_id,
            "source_memory_id": birthday.source_memory_id,
        }

        try:
            validated = BirthdayCreateRequest(**merged_data)
        except ValidationError as error:
            raise InvalidBirthdayDataError(
                f"Invalid birthday data: {error}"
            ) from error

        local_today = self._local_today(validated.timezone)

        try:
            self.occurrence_service.calculate(
                birth_month=validated.birth_month,
                birth_day=validated.birth_day,
                birth_year=validated.birth_year,
                as_of_date=local_today,
                leap_day_policy=validated.leap_day_policy,
            )
        except BirthdayOccurrenceServiceError as error:
            raise InvalidBirthdayDataError(str(error)) from error

        normalized_name = self._normalize_name_key(validated.name)
        duplicate = self._find_duplicate(
            user_id=birthday.user_id,
            normalized_name=normalized_name,
            birth_month=validated.birth_month,
            birth_day=validated.birth_day,
            exclude_birthday_id=birthday.id,
        )

        if duplicate is not None:
            raise DuplicateBirthdayError(
                "A birthday with the same name and date already exists."
            )

        birthday.name = validated.name
        birthday.normalized_name = normalized_name
        birthday.birth_month = validated.birth_month
        birthday.birth_day = validated.birth_day
        birthday.birth_year = validated.birth_year
        birthday.relationship = validated.relationship
        birthday.email = validated.email
        birthday.phone = validated.phone
        birthday.notes = validated.notes
        birthday.timezone = validated.timezone
        birthday.reminder_days_before = list(
            validated.reminder_days_before
        )
        birthday.reminder_time = validated.reminder_time
        birthday.leap_day_policy = validated.leap_day_policy
        birthday.birthday_metadata = (
            dict(validated.birthday_metadata)
            if validated.birthday_metadata is not None
            else None
        )

        updated = self._commit_birthday(birthday)

        self.birthday_notification_service.archive_future_notifications(
            birthday_id=updated.id,
            user_id=updated.user_id,
        )
        self.birthday_notification_service.schedule_birthday_notifications(
            birthday_id=updated.id,
            user_id=updated.user_id,
        )

        return updated

    def list_birthdays(
        self,
        *,
        status: str | None = None,
        relationship: str | None = None,
        include_archived: bool = False,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[Birthday]:
        resolved_user_id = user_id or self.settings.default_user_id
        query = self.db.query(Birthday).filter(
            Birthday.user_id == resolved_user_id
        )

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(Birthday.status == normalized_status)
        elif not include_archived:
            query = query.filter(Birthday.status != "archived")

        normalized_relationship = self._normalize_optional_text(
            relationship
        )

        if normalized_relationship is not None:
            query = query.filter(
                func.lower(Birthday.relationship)
                == normalized_relationship.casefold()
            )

        return (
            query.order_by(
                Birthday.name.asc(),
                Birthday.id.asc(),
            )
            .limit(self._normalize_limit(limit))
            .all()
        )

    def list_upcoming_birthdays(
        self,
        *,
        as_of_date: date,
        upcoming_days: int = 365,
        relationship: str | None = None,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[BirthdayUpcomingRead]:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_window = self._normalize_upcoming_days(
            upcoming_days
        )
        normalized_limit = self._normalize_limit(limit)
        normalized_relationship = self._normalize_optional_text(
            relationship
        )

        query = self.db.query(Birthday).filter(
            Birthday.user_id == resolved_user_id,
            Birthday.status == "active",
        )

        if normalized_relationship is not None:
            query = query.filter(
                func.lower(Birthday.relationship)
                == normalized_relationship.casefold()
            )

        birthdays = query.all()
        upcoming: list[BirthdayUpcomingRead] = []

        for birthday in birthdays:
            try:
                occurrence = self.occurrence_service.calculate(
                    birth_month=birthday.birth_month,
                    birth_day=birthday.birth_day,
                    birth_year=birthday.birth_year,
                    as_of_date=as_of_date,
                    leap_day_policy=birthday.leap_day_policy,
                )
            except BirthdayOccurrenceServiceError as error:
                raise InvalidBirthdayDataError(
                    f"Invalid stored birthday {birthday.id}: {error}"
                ) from error

            if occurrence.days_until > normalized_window:
                continue

            birthday_data = BirthdayRead.model_validate(
                birthday
            ).model_dump()

            upcoming.append(
                BirthdayUpcomingRead(
                    **birthday_data,
                    as_of_date=as_of_date,
                    next_occurrence=occurrence.next_occurrence,
                    days_until=occurrence.days_until,
                    turning_age=occurrence.turning_age,
                )
            )

        upcoming.sort(
            key=lambda item: (
                item.days_until,
                item.name.casefold(),
                item.id,
            )
        )

        return upcoming[:normalized_limit]

    def archive_birthday(
        self,
        *,
        birthday_id: int,
        user_id: int | None = None,
    ) -> Birthday:
        birthday = self._get_required_birthday(
            birthday_id=birthday_id,
            user_id=user_id,
        )

        if birthday.status == "archived":
            self.birthday_notification_service.archive_future_notifications(
                birthday_id=birthday.id,
                user_id=birthday.user_id,
            )
            return birthday

        birthday.status = "archived"
        birthday.archived_at = self._utc_now()

        archived = self._commit_birthday(birthday)

        self.birthday_notification_service.archive_future_notifications(
            birthday_id=archived.id,
            user_id=archived.user_id,
        )

        return archived

    def restore_birthday(
        self,
        *,
        birthday_id: int,
        user_id: int | None = None,
    ) -> Birthday:
        birthday = self._get_required_birthday(
            birthday_id=birthday_id,
            user_id=user_id,
        )

        if birthday.status == "active":
            self.birthday_notification_service.schedule_birthday_notifications(
                birthday_id=birthday.id,
                user_id=birthday.user_id,
            )
            return birthday

        birthday.status = "active"
        birthday.archived_at = None

        restored = self._commit_birthday(birthday)

        self.birthday_notification_service.schedule_birthday_notifications(
            birthday_id=restored.id,
            user_id=restored.user_id,
        )

        return restored

    def _get_required_birthday(
        self,
        *,
        birthday_id: int,
        user_id: int | None,
    ) -> Birthday:
        birthday = self.get_birthday(
            birthday_id=birthday_id,
            user_id=user_id,
        )

        if birthday is None:
            raise BirthdayNotFoundError(
                f"Birthday not found: {birthday_id}"
            )

        return birthday

    def _commit_birthday(
        self,
        birthday: Birthday,
    ) -> Birthday:
        try:
            self.db.commit()
            self.db.refresh(birthday)

            logger.info(
                "Birthday updated",
                extra={
                    "birthday_id": birthday.id,
                    "status": birthday.status,
                },
            )

            return birthday

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_error(error):
                raise DuplicateBirthdayError(
                    "A birthday with the same name and date already exists."
                ) from error

            raise InvalidBirthdayDataError(
                "Birthday could not be updated because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def _find_duplicate(
        self,
        *,
        user_id: int,
        normalized_name: str,
        birth_month: int,
        birth_day: int,
        exclude_birthday_id: int | None = None,
    ) -> Birthday | None:
        query = self.db.query(Birthday).filter(
            Birthday.user_id == user_id,
            Birthday.normalized_name == normalized_name,
            Birthday.birth_month == birth_month,
            Birthday.birth_day == birth_day,
        )

        if exclude_birthday_id is not None:
            query = query.filter(Birthday.id != exclude_birthday_id)

        return query.first()

    def _ensure_sources_exist(
        self,
        *,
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
                raise BirthdaySourceNotFoundError(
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
                raise BirthdaySourceNotFoundError(
                    f"Source memory not found: {source_memory_id}"
                )

    def _normalize_name_key(
        self,
        value: str,
    ) -> str:
        unicode_normalized = unicodedata.normalize("NFKC", value)
        return " ".join(unicode_normalized.casefold().split())

    def _normalize_status(
        self,
        value: str,
    ) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_BIRTHDAY_STATUSES:
            raise InvalidBirthdayStatusError(
                f"Invalid birthday status: {value}"
            )

        return normalized

    def _normalize_optional_text(
        self,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    def _normalize_upcoming_days(
        self,
        value: int,
    ) -> int:
        if value < 0:
            return 0

        if value > 366:
            return 366

        return value

    def _normalize_limit(
        self,
        value: int,
    ) -> int:
        if value < 1:
            return 1

        if value > 100:
            return 100

        return value

    def _local_today(
        self,
        timezone_name: str,
    ) -> date:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise InvalidBirthdayDataError(
                f"Unknown birthday timezone: {timezone_name}"
            ) from error

        return datetime.now(timezone).date()

    def _is_duplicate_error(
        self,
        error: IntegrityError,
    ) -> bool:
        message = str(error.orig).lower()

        return (
            "uq_birthdays_user_name_date" in message
            or (
                "unique constraint failed" in message
                and "birthdays.user_id" in message
                and "birthdays.normalized_name" in message
            )
        )

    def _utc_now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)