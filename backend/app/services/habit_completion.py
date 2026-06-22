from __future__ import annotations

import calendar
import logging
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Habit, HabitCompletion

logger = logging.getLogger(__name__)

VALID_COMPLETION_STATUSES = {
    "pending",
    "completed",
    "missed",
    "skipped",
}

VALID_COMPLETION_ACTIONS = {
    "increment",
    "decrement",
    "complete",
    "mark_missed",
    "skip",
    "reset",
}


class HabitCompletionServiceError(Exception):
    pass


class HabitNotFoundError(HabitCompletionServiceError):
    pass


class HabitNotActiveError(HabitCompletionServiceError):
    pass


class HabitCompletionNotFoundError(HabitCompletionServiceError):
    pass


class InvalidHabitCompletionActionError(HabitCompletionServiceError):
    pass


class InvalidHabitCompletionAmountError(HabitCompletionServiceError):
    pass


class InvalidHabitCompletionTransitionError(HabitCompletionServiceError):
    pass


class InvalidHabitPeriodDateError(HabitCompletionServiceError):
    pass


class InvalidHabitPeriodRangeError(HabitCompletionServiceError):
    pass


class InvalidHabitTimezoneError(HabitCompletionServiceError):
    pass


class InvalidHabitCompletionStatusError(HabitCompletionServiceError):
    pass


class HabitCompletionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def get_or_create_completion(
        self,
        *,
        habit_id: int,
        period_date: date | None = None,
        initial_count: int = 0,
        note: str | None = None,
        completion_metadata: dict | None = None,
        user_id: int | None = None,
    ) -> HabitCompletion:
        resolved_user_id = user_id or self.settings.default_user_id
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=resolved_user_id,
        )

        if habit.status != "active":
            raise HabitNotActiveError(
                f"Habit is not active: {habit_id}"
            )

        self._validate_count(initial_count)

        resolved_date = period_date or self._local_today(habit.timezone)
        self._validate_period_date(habit=habit, period_date=resolved_date)

        period_start, period_end = self._calculate_period(
            habit=habit,
            period_date=resolved_date,
        )

        existing = self._find_completion(
            habit_id=habit.id,
            period_start=period_start,
            user_id=resolved_user_id,
        )

        if existing is not None:
            return existing

        status = "pending"
        completed_at = None

        if initial_count >= habit.target_count:
            status = "completed"
            completed_at = self._utc_now()

        if self._monthly_period_should_be_skipped(
            habit=habit,
            period_date=resolved_date,
        ):
            status = "skipped"
            completed_at = None

        completion = HabitCompletion(
            habit_id=habit.id,
            user_id=resolved_user_id,
            period_start=period_start,
            period_end=period_end,
            status=status,
            completion_count=initial_count,
            target_count_snapshot=habit.target_count,
            completed_at=completed_at,
            missed_at=None,
            note=self._normalize_optional_text(note),
            completion_metadata=completion_metadata or {},
        )

        if status == "completed":
            habit.total_completions += 1

        try:
            self.db.add(completion)
            self.db.commit()
            self.db.refresh(completion)

            logger.info(
                "Habit completion period created",
                extra={
                    "habit_id": habit.id,
                    "completion_id": completion.id,
                    "period_start": str(period_start),
                    "status": completion.status,
                },
            )

            return completion
        except IntegrityError:
            self.db.rollback()

            existing = self._find_completion(
                habit_id=habit.id,
                period_start=period_start,
                user_id=resolved_user_id,
            )

            if existing is not None:
                return existing

            raise
        except Exception:
            self.db.rollback()
            raise

    def get_completion(
        self,
        *,
        completion_id: int,
        user_id: int | None = None,
    ) -> HabitCompletion | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(HabitCompletion)
            .filter(
                HabitCompletion.id == completion_id,
                HabitCompletion.user_id == resolved_user_id,
            )
            .first()
        )

    def list_completions(
        self,
        *,
        habit_id: int,
        status: str | None = None,
        period_after: date | None = None,
        period_before: date | None = None,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[HabitCompletion]:
        resolved_user_id = user_id or self.settings.default_user_id

        self._get_required_habit(
            habit_id=habit_id,
            user_id=resolved_user_id,
        )
        self._validate_period_range(
            period_after=period_after,
            period_before=period_before,
        )

        query = self.db.query(HabitCompletion).filter(
            HabitCompletion.habit_id == habit_id,
            HabitCompletion.user_id == resolved_user_id,
        )

        if status is not None:
            normalized_status = status.strip().lower()

            if normalized_status not in VALID_COMPLETION_STATUSES:
                raise InvalidHabitCompletionStatusError(
                    f"Invalid habit completion status: {status}"
                )

            query = query.filter(
                HabitCompletion.status == normalized_status
            )

        if period_after is not None:
            query = query.filter(
                HabitCompletion.period_start >= period_after
            )

        if period_before is not None:
            query = query.filter(
                HabitCompletion.period_start <= period_before
            )

        return (
            query.order_by(
                HabitCompletion.period_start.desc(),
                HabitCompletion.id.desc(),
            )
            .limit(self._normalize_limit(limit))
            .all()
        )

    def apply_action(
        self,
        *,
        completion_id: int,
        action: str,
        amount: int | None = None,
        note: str | None = None,
        user_id: int | None = None,
    ) -> HabitCompletion:
        resolved_user_id = user_id or self.settings.default_user_id
        completion = self._get_required_completion(
            completion_id=completion_id,
            user_id=resolved_user_id,
        )
        habit = self._get_required_habit(
            habit_id=completion.habit_id,
            user_id=resolved_user_id,
        )

        normalized_action = self._normalize_action(action)
        was_completed = completion.status == "completed"

        if normalized_action == "increment":
            self._increment(completion, amount or 1)

        elif normalized_action == "decrement":
            self._decrement(completion, amount or 1)

        elif normalized_action == "complete":
            self._complete(completion)

        elif normalized_action == "mark_missed":
            self._mark_missed(completion)

        elif normalized_action == "skip":
            self._skip(completion)

        elif normalized_action == "reset":
            self._reset(completion)

        if note is not None:
            completion.note = self._normalize_optional_text(note)

        is_completed = completion.status == "completed"

        if not was_completed and is_completed:
            habit.total_completions += 1
        elif was_completed and not is_completed:
            habit.total_completions = max(
                0,
                habit.total_completions - 1,
            )

        try:
            self.db.commit()
            self.db.refresh(completion)

            logger.info(
                "Habit completion action applied",
                extra={
                    "habit_id": habit.id,
                    "completion_id": completion.id,
                    "action": normalized_action,
                    "status": completion.status,
                },
            )

            return completion
        except Exception:
            self.db.rollback()
            raise

    def _increment(
        self,
        completion: HabitCompletion,
        amount: int,
    ) -> None:
        self._validate_action_amount(amount)
        self._ensure_count_action_allowed(completion)

        completion.completion_count += amount
        completion.missed_at = None

        if (
            completion.completion_count
            >= completion.target_count_snapshot
        ):
            completion.status = "completed"
            completion.completed_at = (
                completion.completed_at or self._utc_now()
            )
        else:
            completion.status = "pending"
            completion.completed_at = None

    def _decrement(
        self,
        completion: HabitCompletion,
        amount: int,
    ) -> None:
        self._validate_action_amount(amount)
        self._ensure_count_action_allowed(completion)

        if amount > completion.completion_count:
            raise InvalidHabitCompletionAmountError(
                "Habit completion decrement cannot exceed current count"
            )

        completion.completion_count -= amount
        completion.missed_at = None

        if (
            completion.completion_count
            >= completion.target_count_snapshot
        ):
            completion.status = "completed"
            completion.completed_at = (
                completion.completed_at or self._utc_now()
            )
        else:
            completion.status = "pending"
            completion.completed_at = None

    def _complete(self, completion: HabitCompletion) -> None:
        completion.completion_count = max(
            completion.completion_count,
            completion.target_count_snapshot,
        )
        completion.status = "completed"
        completion.completed_at = self._utc_now()
        completion.missed_at = None

    def _mark_missed(self, completion: HabitCompletion) -> None:
        if (
            completion.completion_count
            >= completion.target_count_snapshot
        ):
            raise InvalidHabitCompletionTransitionError(
                "A completed habit period cannot be marked missed"
            )

        completion.status = "missed"
        completion.completed_at = None
        completion.missed_at = self._utc_now()

    def _skip(self, completion: HabitCompletion) -> None:
        completion.status = "skipped"
        completion.completed_at = None
        completion.missed_at = None

    def _reset(self, completion: HabitCompletion) -> None:
        completion.status = "pending"
        completion.completion_count = 0
        completion.completed_at = None
        completion.missed_at = None

    def _ensure_count_action_allowed(
        self,
        completion: HabitCompletion,
    ) -> None:
        if completion.status in {"missed", "skipped"}:
            raise InvalidHabitCompletionTransitionError(
                "Reset the habit period before changing its count"
            )

    def _find_completion(
        self,
        *,
        habit_id: int,
        period_start: date,
        user_id: int,
    ) -> HabitCompletion | None:
        return (
            self.db.query(HabitCompletion)
            .filter(
                HabitCompletion.habit_id == habit_id,
                HabitCompletion.user_id == user_id,
                HabitCompletion.period_start == period_start,
            )
            .first()
        )

    def _get_required_completion(
        self,
        *,
        completion_id: int,
        user_id: int,
    ) -> HabitCompletion:
        completion = self.get_completion(
            completion_id=completion_id,
            user_id=user_id,
        )

        if completion is None:
            raise HabitCompletionNotFoundError(
                f"Habit completion not found: {completion_id}"
            )

        return completion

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
            raise HabitNotFoundError(f"Habit not found: {habit_id}")

        return habit

    def _calculate_period(
        self,
        *,
        habit: Habit,
        period_date: date,
    ) -> tuple[date, date]:
        if habit.frequency == "daily":
            period_start = period_date
            period_end = period_date

        elif habit.frequency == "weekly":
            period_start = period_date - timedelta(
                days=period_date.weekday()
            )
            period_end = period_start + timedelta(days=6)

        elif habit.frequency == "monthly":
            final_day = calendar.monthrange(
                period_date.year,
                period_date.month,
            )[1]
            period_start = period_date.replace(day=1)
            period_end = period_date.replace(day=final_day)

        else:
            raise HabitCompletionServiceError(
                f"Unsupported habit frequency: {habit.frequency}"
            )

        period_start = max(period_start, habit.start_date)

        if habit.end_date is not None:
            period_end = min(period_end, habit.end_date)

        return period_start, period_end

    def _monthly_period_should_be_skipped(
        self,
        *,
        habit: Habit,
        period_date: date,
    ) -> bool:
        if habit.frequency != "monthly":
            return False

        if habit.schedule_mode != "fixed":
            return False

        if habit.monthly_overflow_policy != "skip":
            return False

        final_day = calendar.monthrange(
            period_date.year,
            period_date.month,
        )[1]

        return (
            habit.day_of_month is not None
            and habit.day_of_month > final_day
        )

    def _validate_period_date(
        self,
        *,
        habit: Habit,
        period_date: date,
    ) -> None:
        if period_date < habit.start_date:
            raise InvalidHabitPeriodDateError(
                "Habit period date cannot be earlier than start_date"
            )

        if (
            habit.end_date is not None
            and period_date > habit.end_date
        ):
            raise InvalidHabitPeriodDateError(
                "Habit period date cannot be later than end_date"
            )

    def _validate_period_range(
        self,
        *,
        period_after: date | None,
        period_before: date | None,
    ) -> None:
        if (
            period_after is not None
            and period_before is not None
            and period_after > period_before
        ):
            raise InvalidHabitPeriodRangeError(
                "Habit completion period_after cannot be later than "
                "period_before"
            )

    def _local_today(self, timezone_name: str) -> date:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise InvalidHabitTimezoneError(
                f"Unknown habit timezone: {timezone_name}"
            ) from error

        return datetime.now(timezone).date()

    def _normalize_action(self, action: str) -> str:
        normalized_action = action.strip().lower()

        if normalized_action not in VALID_COMPLETION_ACTIONS:
            raise InvalidHabitCompletionActionError(
                f"Invalid habit completion action: {action}"
            )

        return normalized_action

    def _normalize_optional_text(
        self,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    def _validate_count(self, count: int) -> None:
        if count < 0 or count > 100:
            raise InvalidHabitCompletionAmountError(
                "Habit completion count must be between 0 and 100"
            )

    def _validate_action_amount(self, amount: int) -> None:
        if amount < 1 or amount > 100:
            raise InvalidHabitCompletionAmountError(
                "Habit completion action amount must be between 1 and 100"
            )

    def _normalize_limit(self, limit: int) -> int:
        if limit < 1:
            return 1

        if limit > 100:
            return 100

        return limit

    def _utc_now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)