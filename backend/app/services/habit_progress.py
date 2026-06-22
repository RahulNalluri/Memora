from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Habit, HabitCompletion
from backend.app.schemas.habit_progress import HabitProgressRead

logger = logging.getLogger(__name__)

MAX_CALCULATED_PERIODS = 10_000


class HabitProgressServiceError(Exception):
    pass


class HabitProgressHabitNotFoundError(HabitProgressServiceError):
    pass


class InvalidHabitProgressTimezoneError(HabitProgressServiceError):
    pass


class HabitProgressPeriodLimitError(HabitProgressServiceError):
    pass


@dataclass(frozen=True, slots=True)
class HabitPeriod:
    start: date
    end: date


class HabitProgressService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def calculate_progress(
        self,
        *,
        habit_id: int,
        as_of_date: date | None = None,
        user_id: int | None = None,
    ) -> HabitProgressRead:
        resolved_user_id = user_id or self.settings.default_user_id
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=resolved_user_id,
        )
        resolved_date = as_of_date or self._local_today(habit.timezone)
        lifecycle_state = self._lifecycle_state(
            habit=habit,
            as_of_date=resolved_date,
        )

        periods = self._generate_periods(
            habit=habit,
            as_of_date=resolved_date,
        )
        completions = self._load_completions(
            habit=habit,
            periods=periods,
            user_id=resolved_user_id,
        )

        effective_statuses: list[str] = []
        total_completed = 0
        total_missed = 0
        total_skipped = 0

        current_period: HabitPeriod | None = None
        current_status: str | None = None
        current_completion_count = 0
        current_target_count = habit.target_count

        for period in periods:
            completion = completions.get(period.start)
            effective_status = self._effective_status(
                habit=habit,
                period=period,
                completion=completion,
                as_of_date=resolved_date,
            )
            effective_statuses.append(effective_status)

            if effective_status == "completed":
                total_completed += 1
            elif effective_status == "missed":
                total_missed += 1
            elif effective_status == "skipped":
                total_skipped += 1

            if period.start <= resolved_date <= period.end:
                current_period = period
                current_status = effective_status

                if completion is not None:
                    current_completion_count = (
                        completion.completion_count
                    )
                    current_target_count = (
                        completion.target_count_snapshot
                    )

        current_streak, longest_streak = self._calculate_streaks(
            effective_statuses
        )

        if lifecycle_state != "active":
            current_period = None
            current_status = None
            current_completion_count = 0
            current_target_count = habit.target_count

        progress_percentage = self._progress_percentage(
            completion_count=current_completion_count,
            target_count=current_target_count,
        )

        total_tracked = (
            total_completed
            + total_missed
            + total_skipped
        )

        return HabitProgressRead(
            habit_id=habit.id,
            user_id=habit.user_id,
            as_of_date=resolved_date,
            habit_status=habit.status,
            lifecycle_state=lifecycle_state,
            frequency=habit.frequency,
            schedule_mode=habit.schedule_mode,
            period_start=(
                current_period.start
                if current_period is not None
                else None
            ),
            period_end=(
                current_period.end
                if current_period is not None
                else None
            ),
            period_status=current_status,
            completion_count=current_completion_count,
            target_count=current_target_count,
            progress_percentage=progress_percentage,
            current_streak=current_streak,
            longest_streak=longest_streak,
            total_completed_periods=total_completed,
            total_missed_periods=total_missed,
            total_skipped_periods=total_skipped,
            total_tracked_periods=total_tracked,
        )

    def refresh_cached_progress(
        self,
        *,
        habit_id: int,
        as_of_date: date | None = None,
        user_id: int | None = None,
    ) -> HabitProgressRead:
        resolved_user_id = user_id or self.settings.default_user_id
        progress = self.calculate_progress(
            habit_id=habit_id,
            as_of_date=as_of_date,
            user_id=resolved_user_id,
        )
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=resolved_user_id,
        )

        habit.current_streak = progress.current_streak
        habit.longest_streak = progress.longest_streak
        habit.total_completions = (
            progress.total_completed_periods
        )

        try:
            self.db.commit()
            self.db.refresh(habit)

            logger.info(
                "Habit progress cache refreshed",
                extra={
                    "habit_id": habit.id,
                    "current_streak": habit.current_streak,
                    "longest_streak": habit.longest_streak,
                    "total_completions": habit.total_completions,
                },
            )

            return progress
        except Exception:
            self.db.rollback()
            raise

    def _calculate_streaks(
        self,
        statuses: list[str],
    ) -> tuple[int, int]:
        running_streak = 0
        longest_streak = 0

        for status in statuses:
            if status == "completed":
                running_streak += 1
                longest_streak = max(
                    longest_streak,
                    running_streak,
                )
            elif status == "missed":
                running_streak = 0
            elif status in {"pending", "skipped"}:
                continue

        current_streak = 0

        for status in reversed(statuses):
            if status == "completed":
                current_streak += 1
            elif status in {"pending", "skipped"}:
                continue
            elif status == "missed":
                break

        return current_streak, longest_streak

    def _load_completions(
        self,
        *,
        habit: Habit,
        periods: list[HabitPeriod],
        user_id: int,
    ) -> dict[date, HabitCompletion]:
        if not periods:
            return {}

        first_period_start = periods[0].start
        last_period_start = periods[-1].start

        completions = (
            self.db.query(HabitCompletion)
            .filter(
                HabitCompletion.habit_id == habit.id,
                HabitCompletion.user_id == user_id,
                HabitCompletion.period_start >= first_period_start,
                HabitCompletion.period_start <= last_period_start,
            )
            .all()
        )

        valid_period_starts = {
            period.start
            for period in periods
        }

        return {
            completion.period_start: completion
            for completion in completions
            if completion.period_start in valid_period_starts
        }

    def _effective_status(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
        completion: HabitCompletion | None,
        as_of_date: date,
    ) -> str:
        if completion is not None:
            if (
                completion.status == "pending"
                and period.end < as_of_date
            ):
                return "missed"

            return completion.status

        if self._monthly_period_should_be_skipped(
            habit=habit,
            period=period,
        ):
            return "skipped"

        if period.end < as_of_date:
            return "missed"

        return "pending"

    def _generate_periods(
        self,
        *,
        habit: Habit,
        as_of_date: date,
    ) -> list[HabitPeriod]:
        if as_of_date < habit.start_date:
            return []

        effective_end = as_of_date

        if (
            habit.end_date is not None
            and habit.end_date < effective_end
        ):
            effective_end = habit.end_date

        if habit.frequency == "daily":
            periods = self._daily_periods(
                habit=habit,
                effective_end=effective_end,
            )
        elif habit.frequency == "weekly":
            periods = self._weekly_periods(
                habit=habit,
                effective_end=effective_end,
            )
        elif habit.frequency == "monthly":
            periods = self._monthly_periods(
                habit=habit,
                effective_end=effective_end,
            )
        else:
            raise HabitProgressServiceError(
                f"Unsupported habit frequency: {habit.frequency}"
            )

        if len(periods) > MAX_CALCULATED_PERIODS:
            raise HabitProgressPeriodLimitError(
                "Habit progress period calculation limit exceeded"
            )

        return periods

    def _daily_periods(
        self,
        *,
        habit: Habit,
        effective_end: date,
    ) -> list[HabitPeriod]:
        periods: list[HabitPeriod] = []
        cursor = habit.start_date

        while cursor <= effective_end:
            periods.append(
                HabitPeriod(start=cursor, end=cursor)
            )
            cursor += timedelta(days=1)

        return periods

    def _weekly_periods(
        self,
        *,
        habit: Habit,
        effective_end: date,
    ) -> list[HabitPeriod]:
        periods: list[HabitPeriod] = []
        week_start = habit.start_date - timedelta(
            days=habit.start_date.weekday()
        )

        while week_start <= effective_end:
            week_end = week_start + timedelta(days=6)
            period_start = max(week_start, habit.start_date)
            period_end = week_end

            if habit.end_date is not None:
                period_end = min(period_end, habit.end_date)

            periods.append(
                HabitPeriod(
                    start=period_start,
                    end=period_end,
                )
            )
            week_start += timedelta(days=7)

        return periods

    def _monthly_periods(
        self,
        *,
        habit: Habit,
        effective_end: date,
    ) -> list[HabitPeriod]:
        periods: list[HabitPeriod] = []
        year = habit.start_date.year
        month = habit.start_date.month

        while date(year, month, 1) <= effective_end:
            final_day = calendar.monthrange(year, month)[1]
            month_start = date(year, month, 1)
            month_end = date(year, month, final_day)

            period_start = max(month_start, habit.start_date)
            period_end = month_end

            if habit.end_date is not None:
                period_end = min(period_end, habit.end_date)

            periods.append(
                HabitPeriod(
                    start=period_start,
                    end=period_end,
                )
            )

            if month == 12:
                year += 1
                month = 1
            else:
                month += 1

        return periods

    def _monthly_period_should_be_skipped(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
    ) -> bool:
        if habit.frequency != "monthly":
            return False

        if habit.schedule_mode != "fixed":
            return False

        if habit.monthly_overflow_policy != "skip":
            return False

        if habit.day_of_month is None:
            return False

        final_day = calendar.monthrange(
            period.start.year,
            period.start.month,
        )[1]

        return habit.day_of_month > final_day

    def _lifecycle_state(
        self,
        *,
        habit: Habit,
        as_of_date: date,
    ) -> str:
        if as_of_date < habit.start_date:
            return "not_started"

        if (
            habit.end_date is not None
            and as_of_date > habit.end_date
        ):
            return "ended"

        return "active"

    def _progress_percentage(
        self,
        *,
        completion_count: int,
        target_count: int,
    ) -> float:
        return round(
            min(
                100.0,
                (completion_count / target_count) * 100,
            ),
            2,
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
            raise HabitProgressHabitNotFoundError(
                f"Habit not found: {habit_id}"
            )

        return habit

    def _local_today(self, timezone_name: str) -> date:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise InvalidHabitProgressTimezoneError(
                f"Unknown habit timezone: {timezone_name}"
            ) from error

        return datetime.now(timezone).date()