from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.app.db.models import Habit

DEFAULT_MAX_PERIODS = 10_000


class HabitPeriodServiceError(Exception):
    pass


class InvalidHabitPeriodDateError(HabitPeriodServiceError):
    pass


class InvalidHabitPeriodFrequencyError(HabitPeriodServiceError):
    pass


class InvalidHabitPeriodTimezoneError(HabitPeriodServiceError):
    pass


class InvalidHabitPeriodScheduleError(HabitPeriodServiceError):
    pass


class HabitPeriodLimitError(HabitPeriodServiceError):
    pass


@dataclass(frozen=True, slots=True)
class HabitPeriod:
    start: date
    end: date


class HabitPeriodService:
    def __init__(
        self,
        *,
        max_periods: int = DEFAULT_MAX_PERIODS,
    ) -> None:
        self.max_periods = max(1, max_periods)

    def local_today(self, timezone_name: str) -> date:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise InvalidHabitPeriodTimezoneError(
                f"Unknown habit timezone: {timezone_name}"
            ) from error

        return datetime.now(timezone).date()

    def lifecycle_state(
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

    def calculate_period(
        self,
        *,
        habit: Habit,
        period_date: date,
    ) -> HabitPeriod:
        self.validate_period_date(
            habit=habit,
            period_date=period_date,
        )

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
            raise InvalidHabitPeriodFrequencyError(
                f"Unsupported habit frequency: {habit.frequency}"
            )

        period_start = max(period_start, habit.start_date)

        if habit.end_date is not None:
            period_end = min(period_end, habit.end_date)

        return HabitPeriod(
            start=period_start,
            end=period_end,
        )

    def generate_periods(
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
            return self._daily_periods(
                habit=habit,
                effective_end=effective_end,
            )

        if habit.frequency == "weekly":
            return self._weekly_periods(
                habit=habit,
                effective_end=effective_end,
            )

        if habit.frequency == "monthly":
            return self._monthly_periods(
                habit=habit,
                effective_end=effective_end,
            )

        raise InvalidHabitPeriodFrequencyError(
            f"Unsupported habit frequency: {habit.frequency}"
        )

    def fixed_schedule_dates(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
    ) -> list[date]:
        if habit.frequency == "daily":
            return [period.start]

        if habit.schedule_mode != "fixed":
            return []

        if habit.frequency == "weekly":
            return self._fixed_weekly_dates(
                habit=habit,
                period=period,
            )

        if habit.frequency == "monthly":
            return self._fixed_monthly_dates(
                habit=habit,
                period=period,
            )

        raise InvalidHabitPeriodFrequencyError(
            f"Unsupported habit frequency: {habit.frequency}"
        )

    def validate_period_date(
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

    def should_skip_period(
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

    def _fixed_weekly_dates(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
    ) -> list[date]:
        invalid_days = [
            weekday
            for weekday in habit.days_of_week
            if (
                not isinstance(weekday, int)
                or weekday < 0
                or weekday > 6
            )
        ]

        if invalid_days:
            raise InvalidHabitPeriodScheduleError(
                "Fixed weekly habit days_of_week must contain values "
                "between 0 and 6"
            )

        canonical_week_start = (
            period.start
            - timedelta(days=period.start.weekday())
        )

        scheduled_dates = {
            canonical_week_start + timedelta(days=weekday)
            for weekday in habit.days_of_week
        }

        return sorted(
            scheduled_date
            for scheduled_date in scheduled_dates
            if period.start <= scheduled_date <= period.end
        )

    def _fixed_monthly_dates(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
    ) -> list[date]:
        if habit.day_of_month is None:
            raise InvalidHabitPeriodScheduleError(
                "Fixed monthly habits require day_of_month"
            )

        final_day = calendar.monthrange(
            period.start.year,
            period.start.month,
        )[1]

        if habit.day_of_month > final_day:
            if habit.monthly_overflow_policy == "skip":
                return []

            if habit.monthly_overflow_policy == "last_day":
                resolved_day = final_day
            else:
                raise InvalidHabitPeriodScheduleError(
                    "Fixed monthly habits require a valid "
                    "monthly_overflow_policy"
                )
        else:
            resolved_day = habit.day_of_month

        scheduled_date = date(
            period.start.year,
            period.start.month,
            resolved_day,
        )

        if not period.start <= scheduled_date <= period.end:
            return []

        return [scheduled_date]

    def _daily_periods(
        self,
        *,
        habit: Habit,
        effective_end: date,
    ) -> list[HabitPeriod]:
        periods: list[HabitPeriod] = []
        cursor = habit.start_date

        while cursor <= effective_end:
            self._ensure_capacity(periods)
            periods.append(
                HabitPeriod(
                    start=cursor,
                    end=cursor,
                )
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
            self._ensure_capacity(periods)

            week_end = week_start + timedelta(days=6)
            period_start = max(
                week_start,
                habit.start_date,
            )
            period_end = week_end

            if habit.end_date is not None:
                period_end = min(
                    period_end,
                    habit.end_date,
                )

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
            self._ensure_capacity(periods)

            final_day = calendar.monthrange(
                year,
                month,
            )[1]
            month_start = date(year, month, 1)
            month_end = date(year, month, final_day)

            period_start = max(
                month_start,
                habit.start_date,
            )
            period_end = month_end

            if habit.end_date is not None:
                period_end = min(
                    period_end,
                    habit.end_date,
                )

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

    def _ensure_capacity(
        self,
        periods: list[HabitPeriod],
    ) -> None:
        if len(periods) >= self.max_periods:
            raise HabitPeriodLimitError(
                "Habit period calculation limit exceeded"
            )