from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Habit, Memory, Message
from backend.app.schemas.habit import HabitCreateRequest

logger = logging.getLogger(__name__)

VALID_HABIT_STATUSES = {"active", "paused", "archived"}
VALID_HABIT_FREQUENCIES = {"daily", "weekly", "monthly"}
VALID_HABIT_SCHEDULE_MODES = {"fixed", "flexible"}


class HabitServiceError(Exception):
    pass


class InvalidHabitDataError(HabitServiceError):
    pass


class InvalidHabitStatusError(HabitServiceError):
    pass


class InvalidHabitFrequencyError(HabitServiceError):
    pass


class InvalidHabitScheduleModeError(HabitServiceError):
    pass


class InvalidHabitStateTransitionError(HabitServiceError):
    pass


class HabitNotFoundError(HabitServiceError):
    pass


class HabitSourceNotFoundError(HabitServiceError):
    pass


class HabitEndedError(HabitServiceError):
    pass


class HabitService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_habit(
        self,
        *,
        title: str,
        description: str | None = None,
        frequency: str = "daily",
        schedule_mode: str | None = None,
        target_count: int = 1,
        days_of_week: list[int] | None = None,
        day_of_month: int | None = None,
        monthly_overflow_policy: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        timezone: str = "UTC",
        reminder_times: list[time] | None = None,
        source_message_id: int | None = None,
        source_memory_id: int | None = None,
        habit_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> Habit:
        resolved_user_id = user_id or self.settings.default_user_id

        try:
            request = HabitCreateRequest(
                title=title,
                description=description,
                frequency=frequency,
                schedule_mode=schedule_mode,
                target_count=target_count,
                days_of_week=days_of_week or [],
                day_of_month=day_of_month,
                monthly_overflow_policy=monthly_overflow_policy,
                start_date=start_date,
                end_date=end_date,
                timezone=timezone,
                reminder_times=reminder_times or [],
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                habit_metadata=habit_metadata,
            )
        except ValidationError as error:
            raise InvalidHabitDataError(
                f"Invalid habit data: {error}"
            ) from error

        resolved_start_date = request.start_date or self._local_today(
            request.timezone
        )

        if (
            request.end_date is not None
            and request.end_date < resolved_start_date
        ):
            raise InvalidHabitDataError(
                "Habit end_date cannot be earlier than the resolved start_date"
            )

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
        )

        habit = Habit(
            user_id=resolved_user_id,
            title=request.title,
            description=request.description,
            status="active",
            frequency=request.frequency,
            schedule_mode=request.schedule_mode,
            target_count=request.target_count,
            days_of_week=list(request.days_of_week),
            day_of_month=request.day_of_month,
            monthly_overflow_policy=request.monthly_overflow_policy,
            start_date=resolved_start_date,
            end_date=request.end_date,
            timezone=request.timezone,
            reminder_times=[
                reminder_time.isoformat(timespec="seconds")
                for reminder_time in request.reminder_times
            ],
            current_streak=0,
            longest_streak=0,
            total_completions=0,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            habit_metadata=dict(request.habit_metadata or {}),
        )

        try:
            self.db.add(habit)
            self.db.commit()
            self.db.refresh(habit)

            logger.info(
                "Habit created",
                extra={
                    "habit_id": habit.id,
                    "user_id": resolved_user_id,
                    "frequency": habit.frequency,
                    "schedule_mode": habit.schedule_mode,
                },
            )

            return habit
        except Exception:
            self.db.rollback()
            raise

    def get_habit(
        self,
        *,
        habit_id: int,
        user_id: int | None = None,
    ) -> Habit | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(Habit)
            .filter(
                Habit.id == habit_id,
                Habit.user_id == resolved_user_id,
            )
            .first()
        )

    def list_habits(
        self,
        *,
        status: str | None = None,
        frequency: str | None = None,
        schedule_mode: str | None = None,
        include_archived: bool = False,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[Habit]:
        resolved_user_id = user_id or self.settings.default_user_id
        query = self.db.query(Habit).filter(
            Habit.user_id == resolved_user_id
        )

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(Habit.status == normalized_status)
        elif not include_archived:
            query = query.filter(Habit.status != "archived")

        if frequency is not None:
            normalized_frequency = self._normalize_frequency(frequency)
            query = query.filter(
                Habit.frequency == normalized_frequency
            )

        if schedule_mode is not None:
            normalized_schedule_mode = self._normalize_schedule_mode(
                schedule_mode
            )
            query = query.filter(
                Habit.schedule_mode == normalized_schedule_mode
            )

        return (
            query.order_by(
                Habit.created_at.desc(),
                Habit.id.desc(),
            )
            .limit(self._normalize_limit(limit))
            .all()
        )

    def pause_habit(
        self,
        *,
        habit_id: int,
        user_id: int | None = None,
    ) -> Habit:
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=user_id,
        )

        if habit.status == "archived":
            raise InvalidHabitStateTransitionError(
                "Archived habits cannot be paused"
            )

        if habit.status == "paused":
            return habit

        habit.status = "paused"
        habit.paused_at = self._utc_now()
        habit.archived_at = None

        return self._commit_habit(habit)

    def resume_habit(
        self,
        *,
        habit_id: int,
        user_id: int | None = None,
    ) -> Habit:
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=user_id,
        )

        if habit.status == "archived":
            raise InvalidHabitStateTransitionError(
                "Archived habits cannot be resumed"
            )

        if habit.status == "active":
            return habit

        local_today = self._local_today(habit.timezone)

        if (
            habit.end_date is not None
            and habit.end_date < local_today
        ):
            raise HabitEndedError(
                "An ended habit cannot be resumed"
            )

        habit.status = "active"
        habit.paused_at = None
        habit.archived_at = None

        return self._commit_habit(habit)

    def archive_habit(
        self,
        *,
        habit_id: int,
        user_id: int | None = None,
    ) -> Habit:
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=user_id,
        )

        if habit.status == "archived":
            return habit

        habit.status = "archived"
        habit.archived_at = self._utc_now()
        habit.paused_at = None

        return self._commit_habit(habit)

    def _get_required_habit(
        self,
        *,
        habit_id: int,
        user_id: int | None,
    ) -> Habit:
        habit = self.get_habit(
            habit_id=habit_id,
            user_id=user_id,
        )

        if habit is None:
            raise HabitNotFoundError(f"Habit not found: {habit_id}")

        return habit

    def _commit_habit(self, habit: Habit) -> Habit:
        try:
            self.db.commit()
            self.db.refresh(habit)

            logger.info(
                "Habit state updated",
                extra={
                    "habit_id": habit.id,
                    "status": habit.status,
                },
            )

            return habit
        except Exception:
            self.db.rollback()
            raise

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
                raise HabitSourceNotFoundError(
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
                raise HabitSourceNotFoundError(
                    f"Source memory not found: {source_memory_id}"
                )

    def _normalize_status(self, value: str) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_HABIT_STATUSES:
            raise InvalidHabitStatusError(
                f"Invalid habit status: {value}"
            )

        return normalized

    def _normalize_frequency(self, value: str) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_HABIT_FREQUENCIES:
            raise InvalidHabitFrequencyError(
                f"Invalid habit frequency: {value}"
            )

        return normalized

    def _normalize_schedule_mode(self, value: str) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_HABIT_SCHEDULE_MODES:
            raise InvalidHabitScheduleModeError(
                f"Invalid habit schedule mode: {value}"
            )

        return normalized

    def _local_today(self, timezone_name: str) -> date:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise InvalidHabitDataError(
                f"Unknown habit timezone: {timezone_name}"
            ) from error

        return datetime.now(timezone).date()

    def _normalize_limit(self, limit: int) -> int:
        if limit < 1:
            return 1

        if limit > 100:
            return 100

        return limit

    def _utc_now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)