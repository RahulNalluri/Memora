from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Habit, HabitCompletion
from backend.app.schemas.habit_dashboard import (
    HabitDashboardItemRead,
    HabitDashboardRead,
)
from backend.app.services.habit_period import (
    HabitPeriod,
    HabitPeriodService,
    HabitPeriodServiceError,
)

logger = logging.getLogger(__name__)


class HabitDashboardServiceError(Exception):
    pass


class InvalidHabitDashboardGeneratedAtError(
    HabitDashboardServiceError
):
    pass


class HabitDashboardCalculationError(
    HabitDashboardServiceError
):
    pass


class HabitDashboardService:
    def __init__(
        self,
        db: Session,
        period_service: HabitPeriodService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.period_service = period_service or HabitPeriodService()

    def get_dashboard(
        self,
        *,
        as_of_date: date,
        generated_at: datetime | None = None,
        user_id: int | None = None,
    ) -> HabitDashboardRead:
        resolved_user_id = user_id or self.settings.default_user_id
        resolved_generated_at = self._normalize_generated_at(generated_at)

        habits = self._load_active_habits(user_id=resolved_user_id)
        active_habits: list[Habit] = []
        due_habits: list[tuple[Habit, HabitPeriod]] = []

        try:
            for habit in habits:
                lifecycle_state = self.period_service.lifecycle_state(
                    habit=habit,
                    as_of_date=as_of_date,
                )

                if lifecycle_state != "active":
                    continue

                active_habits.append(habit)

                period = self.period_service.calculate_period(
                    habit=habit,
                    period_date=as_of_date,
                )

                if self._is_due_on_date(
                    habit=habit,
                    period=period,
                    as_of_date=as_of_date,
                ):
                    due_habits.append((habit, period))

        except HabitPeriodServiceError as error:
            raise HabitDashboardCalculationError(str(error)) from error

        completions = self._load_due_completions(
            due_habits=due_habits,
            user_id=resolved_user_id,
        )

        items = [
            self._build_item(
                habit=habit,
                period=period,
                completion=completions.get(
                    (habit.id, period.start)
                ),
                generated_at=resolved_generated_at,
            )
            for habit, period in due_habits
        ]
        items.sort(key=self._item_sort_key)

        status_counts = {
            "completed": 0,
            "pending": 0,
            "missed": 0,
            "skipped": 0,
        }

        for item in items:
            if item.status not in status_counts:
                raise HabitDashboardCalculationError(
                    f"Unsupported habit completion status: {item.status}"
                )

            status_counts[item.status] += 1

        dashboard = HabitDashboardRead(
            as_of_date=as_of_date,
            generated_at=resolved_generated_at,
            active_habits=len(active_habits),
            due_on_date=len(items),
            completed_due=status_counts["completed"],
            pending_due=status_counts["pending"],
            missed_due=status_counts["missed"],
            skipped_due=status_counts["skipped"],
            best_current_streak=max(
                (
                    habit.current_streak
                    for habit in active_habits
                ),
                default=0,
            ),
            total_completions=sum(
                habit.total_completions
                for habit in active_habits
            ),
            items=items,
        )

        logger.info(
            "Habit dashboard generated",
            extra={
                "user_id": resolved_user_id,
                "as_of_date": as_of_date.isoformat(),
                "active_habits": dashboard.active_habits,
                "due_on_date": dashboard.due_on_date,
                "completed_due": dashboard.completed_due,
                "pending_due": dashboard.pending_due,
                "missed_due": dashboard.missed_due,
                "skipped_due": dashboard.skipped_due,
            },
        )

        return dashboard

    def _load_active_habits(
        self,
        *,
        user_id: int,
    ) -> list[Habit]:
        return (
            self.db.query(Habit)
            .filter(
                Habit.user_id == user_id,
                Habit.status == "active",
            )
            .order_by(
                Habit.title.asc(),
                Habit.id.asc(),
            )
            .all()
        )

    def _load_due_completions(
        self,
        *,
        due_habits: list[tuple[Habit, HabitPeriod]],
        user_id: int,
    ) -> dict[tuple[int, date], HabitCompletion]:
        if not due_habits:
            return {}

        habit_ids = {
            habit.id
            for habit, _ in due_habits
        }
        period_starts = {
            period.start
            for _, period in due_habits
        }
        expected_keys = {
            (habit.id, period.start)
            for habit, period in due_habits
        }

        completions = (
            self.db.query(HabitCompletion)
            .filter(
                HabitCompletion.user_id == user_id,
                HabitCompletion.habit_id.in_(habit_ids),
                HabitCompletion.period_start.in_(period_starts),
            )
            .all()
        )

        return {
            (completion.habit_id, completion.period_start): completion
            for completion in completions
            if (
                completion.habit_id,
                completion.period_start,
            )
            in expected_keys
        }

    def _is_due_on_date(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
        as_of_date: date,
    ) -> bool:
        if self.period_service.should_skip_period(
            habit=habit,
            period=period,
        ):
            return False

        if habit.frequency == "daily":
            return True

        if habit.schedule_mode == "flexible":
            return as_of_date == period.end

        schedule_dates = self.period_service.fixed_schedule_dates(
            habit=habit,
            period=period,
        )

        return as_of_date in schedule_dates

    def _build_item(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
        completion: HabitCompletion | None,
        generated_at: datetime,
    ) -> HabitDashboardItemRead:
        status = self._effective_status(
            habit=habit,
            period=period,
            completion=completion,
            generated_at=generated_at,
        )

        if completion is None:
            completion_id = None
            completion_count = 0
            target_count = habit.target_count
        else:
            completion_id = completion.id
            completion_count = completion.completion_count
            target_count = completion.target_count_snapshot

        progress_percentage = round(
            min(
                (completion_count / target_count) * 100,
                100.0,
            ),
            2,
        )

        return HabitDashboardItemRead(
            habit_id=habit.id,
            completion_id=completion_id,
            title=habit.title,
            frequency=habit.frequency,
            schedule_mode=habit.schedule_mode,
            timezone=habit.timezone,
            period_start=period.start,
            period_end=period.end,
            status=status,
            completion_count=completion_count,
            target_count=target_count,
            progress_percentage=progress_percentage,
            current_streak=habit.current_streak,
            longest_streak=habit.longest_streak,
            reminder_times=self._normalize_reminder_times(
                habit.reminder_times
            ),
        )

    def _effective_status(
        self,
        *,
        habit: Habit,
        period: HabitPeriod,
        completion: HabitCompletion | None,
        generated_at: datetime,
    ) -> str:
        status = (
            completion.status
            if completion is not None
            else "pending"
        )

        if status != "pending":
            return status

        local_generated_date = generated_at.astimezone(
            self._timezone(habit.timezone)
        ).date()

        if period.end < local_generated_date:
            return "missed"

        return "pending"

    def _normalize_reminder_times(
        self,
        values: list[str | time],
    ) -> list[time]:
        normalized: set[time] = set()

        for value in values:
            if isinstance(value, time):
                parsed = value
            else:
                try:
                    parsed = time.fromisoformat(value)
                except (TypeError, ValueError) as error:
                    raise HabitDashboardCalculationError(
                        f"Invalid habit reminder time: {value}"
                    ) from error

            if parsed.tzinfo is not None:
                raise HabitDashboardCalculationError(
                    "Habit reminder times must not include timezone offsets."
                )

            normalized.add(parsed)

        return sorted(normalized)

    def _timezone(self, timezone_name: str) -> ZoneInfo:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise HabitDashboardCalculationError(
                f"Unknown habit timezone: {timezone_name}"
            ) from error

    def _item_sort_key(
        self,
        item: HabitDashboardItemRead,
    ) -> tuple[int, str, int]:
        status_order = {
            "pending": 0,
            "missed": 1,
            "completed": 2,
            "skipped": 3,
        }

        return (
            status_order.get(item.status, 99),
            item.title.casefold(),
            item.habit_id,
        )

    def _normalize_generated_at(
        self,
        value: datetime | None,
    ) -> datetime:
        if value is None:
            return datetime.now(UTC)

        if value.tzinfo is None or value.utcoffset() is None:
            raise InvalidHabitDashboardGeneratedAtError(
                "Habit dashboard generated_at must be timezone-aware."
            )

        return value.astimezone(UTC)