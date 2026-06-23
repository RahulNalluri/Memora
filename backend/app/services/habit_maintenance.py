from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend.app.db.models import Habit, HabitCompletion
from backend.app.services.habit_completion import (
    HabitCompletionService,
)
from backend.app.services.habit_notification import (
    HabitNotificationService,
)
from backend.app.services.habit_period import (
    HabitPeriod,
    HabitPeriodService,
)
from backend.app.services.habit_progress import (
    HabitProgressService,
)

logger = logging.getLogger(__name__)


class HabitMaintenanceServiceError(Exception):
    pass


class HabitMaintenanceHabitNotFoundError(
    HabitMaintenanceServiceError
):
    pass


class HabitMaintenanceTimezoneError(
    HabitMaintenanceServiceError
):
    pass


@dataclass(slots=True)
class HabitMaintenanceResult:
    processed_habit_ids: list[int] = field(
        default_factory=list
    )
    failed_habit_ids: list[int] = field(
        default_factory=list
    )
    created_completion_ids: list[int] = field(
        default_factory=list
    )
    marked_missed_ids: list[int] = field(
        default_factory=list
    )
    created_skipped_ids: list[int] = field(
        default_factory=list
    )
    repaired_completion_ids: list[int] = field(
        default_factory=list
    )
    refreshed_habit_ids: list[int] = field(
        default_factory=list
    )
    created_notification_ids: list[int] = field(
        default_factory=list
    )
    existing_notification_ids: list[int] = field(
        default_factory=list
    )
    archived_notification_ids: list[int] = field(
        default_factory=list
    )
    notification_failed_habit_ids: list[int] = field(
        default_factory=list
    )
    next_cursor: int | None = None

    @property
    def processed_count(self) -> int:
        return len(self.processed_habit_ids)

    @property
    def failed_count(self) -> int:
        return len(self.failed_habit_ids)

    @property
    def created_count(self) -> int:
        return len(self.created_completion_ids)

    @property
    def missed_count(self) -> int:
        return len(self.marked_missed_ids)

    @property
    def skipped_count(self) -> int:
        return len(self.created_skipped_ids)

    @property
    def repaired_count(self) -> int:
        return len(self.repaired_completion_ids)

    @property
    def refreshed_count(self) -> int:
        return len(self.refreshed_habit_ids)

    @property
    def created_notification_count(self) -> int:
        return len(self.created_notification_ids)

    @property
    def existing_notification_count(self) -> int:
        return len(self.existing_notification_ids)

    @property
    def archived_notification_count(self) -> int:
        return len(self.archived_notification_ids)

    @property
    def notification_failed_count(self) -> int:
        return len(self.notification_failed_habit_ids)

    def merge(
        self,
        other: HabitMaintenanceResult,
    ) -> None:
        self.processed_habit_ids.extend(
            other.processed_habit_ids
        )
        self.failed_habit_ids.extend(
            other.failed_habit_ids
        )
        self.created_completion_ids.extend(
            other.created_completion_ids
        )
        self.marked_missed_ids.extend(
            other.marked_missed_ids
        )
        self.created_skipped_ids.extend(
            other.created_skipped_ids
        )
        self.repaired_completion_ids.extend(
            other.repaired_completion_ids
        )
        self.refreshed_habit_ids.extend(
            other.refreshed_habit_ids
        )
        self.created_notification_ids.extend(
            other.created_notification_ids
        )
        self.existing_notification_ids.extend(
            other.existing_notification_ids
        )
        self.archived_notification_ids.extend(
            other.archived_notification_ids
        )
        self.notification_failed_habit_ids.extend(
            other.notification_failed_habit_ids
        )


class HabitMaintenanceService:
    def __init__(
        self,
        db: Session,
        period_service: HabitPeriodService | None = None,
        completion_service: HabitCompletionService | None = None,
        progress_service: HabitProgressService | None = None,
        notification_service: HabitNotificationService | None = None,
    ) -> None:
        self.db = db
        self.period_service = (
            period_service or HabitPeriodService()
        )
        self.completion_service = (
            completion_service
            or HabitCompletionService(
                db=db,
                period_service=self.period_service,
            )
        )
        self.progress_service = (
            progress_service
            or HabitProgressService(
                db=db,
                period_service=self.period_service,
            )
        )
        self.notification_service = (
            notification_service
            or HabitNotificationService(
                db=db,
                period_service=self.period_service,
            )
        )

    def process_active_habits(
        self,
        *,
        execution_time: datetime | None = None,
        user_id: int | None = None,
        after_habit_id: int | None = None,
        limit: int = 100,
    ) -> HabitMaintenanceResult:
        resolved_execution_time = (
            self._normalize_execution_time(
                execution_time
            )
        )
        normalized_limit = self._normalize_limit(limit)
        normalized_cursor = max(
            0,
            after_habit_id or 0,
        )

        query = self.db.query(Habit).filter(
            Habit.status == "active",
            Habit.id > normalized_cursor,
        )

        if user_id is not None:
            query = query.filter(
                Habit.user_id == user_id
            )

        fetched_habits = (
            query.order_by(Habit.id.asc())
            .limit(normalized_limit + 1)
            .all()
        )

        has_more = (
            len(fetched_habits) > normalized_limit
        )
        habits = fetched_habits[:normalized_limit]
        result = HabitMaintenanceResult()

        for habit in habits:
            try:
                habit_result = self.process_habit(
                    habit_id=habit.id,
                    execution_time=(
                        resolved_execution_time
                    ),
                    user_id=habit.user_id,
                )
                result.merge(habit_result)
            except Exception:
                logger.exception(
                    "Habit maintenance failed",
                    extra={
                        "habit_id": habit.id,
                        "user_id": habit.user_id,
                    },
                )
                result.failed_habit_ids.append(
                    habit.id
                )

        if has_more and habits:
            result.next_cursor = habits[-1].id

        logger.info(
            "Habit maintenance batch completed",
            extra={
                "processed_count": (
                    result.processed_count
                ),
                "failed_count": result.failed_count,
                "created_count": result.created_count,
                "missed_count": result.missed_count,
                "skipped_count": result.skipped_count,
                "repaired_count": result.repaired_count,
                "refreshed_count": (
                    result.refreshed_count
                ),
                "created_notification_count": (
                    result.created_notification_count
                ),
                "existing_notification_count": (
                    result.existing_notification_count
                ),
                "archived_notification_count": (
                    result.archived_notification_count
                ),
                "notification_failed_count": (
                    result.notification_failed_count
                ),
                "next_cursor": result.next_cursor,
            },
        )

        return result

    def process_habit(
        self,
        *,
        habit_id: int,
        execution_time: datetime | None = None,
        user_id: int,
    ) -> HabitMaintenanceResult:
        habit = self._get_required_habit(
            habit_id=habit_id,
            user_id=user_id,
        )

        if habit.status != "active":
            return HabitMaintenanceResult()

        resolved_execution_time = (
            self._normalize_execution_time(
                execution_time
            )
        )
        local_date = self._local_date(
            timezone_name=habit.timezone,
            execution_time=resolved_execution_time,
        )
        periods = self.period_service.generate_periods(
            habit=habit,
            as_of_date=local_date,
        )
        existing_completions = (
            self._load_completions(
                habit=habit,
                periods=periods,
                user_id=user_id,
            )
        )

        result = HabitMaintenanceResult(
            processed_habit_ids=[habit.id]
        )

        for period in periods:
            completion = existing_completions.get(
                period.start
            )

            if completion is None:
                completion = (
                    self.completion_service
                    .get_or_create_completion(
                        habit_id=habit.id,
                        period_date=period.start,
                        initial_count=0,
                        user_id=user_id,
                        completion_metadata={
                            "created_by": (
                                "habit_maintenance"
                            ),
                        },
                    )
                )
                existing_completions[
                    period.start
                ] = completion
                result.created_completion_ids.append(
                    completion.id
                )

                if completion.status == "skipped":
                    result.created_skipped_ids.append(
                        completion.id
                    )

            if (
                completion.status == "pending"
                and completion.completion_count
                >= completion.target_count_snapshot
            ):
                completion = (
                    self.completion_service
                    .apply_action(
                        completion_id=completion.id,
                        action="complete",
                        user_id=user_id,
                    )
                )
                existing_completions[
                    period.start
                ] = completion
                result.repaired_completion_ids.append(
                    completion.id
                )

            elif (
                completion.status == "pending"
                and period.end < local_date
            ):
                completion = (
                    self.completion_service
                    .apply_action(
                        completion_id=completion.id,
                        action="mark_missed",
                        user_id=user_id,
                    )
                )
                existing_completions[
                    period.start
                ] = completion
                result.marked_missed_ids.append(
                    completion.id
                )

        self.progress_service.refresh_cached_progress(
            habit_id=habit.id,
            as_of_date=local_date,
            user_id=user_id,
        )
        result.refreshed_habit_ids.append(
            habit.id
        )

        try:
            notification_result = (
                self.notification_service
                .schedule_habit_notifications(
                    habit_id=habit.id,
                    execution_time=(
                        resolved_execution_time
                    ),
                    user_id=user_id,
                )
            )

            result.created_notification_ids.extend(
                notification_result
                .created_notification_ids
            )
            result.existing_notification_ids.extend(
                notification_result
                .existing_notification_ids
            )
            result.archived_notification_ids.extend(
                notification_result
                .archived_notification_ids
            )
        except Exception:
            logger.exception(
                "Habit notification scheduling failed",
                extra={
                    "habit_id": habit.id,
                    "user_id": user_id,
                },
            )
            result.notification_failed_habit_ids.append(
                habit.id
            )

        return result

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
        valid_period_starts = {
            period.start
            for period in periods
        }

        completions = (
            self.db.query(HabitCompletion)
            .filter(
                HabitCompletion.habit_id == habit.id,
                HabitCompletion.user_id == user_id,
                HabitCompletion.period_start
                >= first_period_start,
                HabitCompletion.period_start
                <= last_period_start,
            )
            .all()
        )

        return {
            completion.period_start: completion
            for completion in completions
            if completion.period_start
            in valid_period_starts
        }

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
            raise HabitMaintenanceHabitNotFoundError(
                f"Habit not found: {habit_id}"
            )

        return habit

    def _local_date(
        self,
        *,
        timezone_name: str,
        execution_time: datetime,
    ) -> date:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise HabitMaintenanceTimezoneError(
                f"Unknown habit timezone: "
                f"{timezone_name}"
            ) from error

        return execution_time.astimezone(
            timezone
        ).date()

    def _normalize_execution_time(
        self,
        value: datetime | None,
    ) -> datetime:
        if value is None:
            return datetime.now(UTC)

        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)

        return value.astimezone(UTC)

    def _normalize_limit(
        self,
        limit: int,
    ) -> int:
        if limit < 1:
            return 1

        if limit > 1000:
            return 1000

        return limit