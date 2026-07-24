from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Callable

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Reminder, Task, WatchlistItem
from backend.app.schemas.daily_briefing import (
    DailyBriefingPriority,
    DailyBriefingSection,
    DailyBriefingSectionType,
    DailyBriefingSourceItem,
)
from backend.app.services.birthday import BirthdayService
from backend.app.services.email import (
    EmailService,
    daily_briefing_email_kind,
)
from backend.app.services.habit_dashboard import HabitDashboardService
from backend.app.services.opportunity_preference import (
    OpportunityPreferenceService,
)
from backend.app.services.opportunity_preference import (
    OpportunityPreferenceService,
)

logger = logging.getLogger(__name__)

MAX_ITEMS_PER_SECTION = 10
EMAIL_LOOKBACK_DAYS = 7


class DailyBriefingContextService:
    def __init__(
        self,
        db: Session,
        birthday_service: BirthdayService | None = None,
        email_service: EmailService | None = None,
        habit_dashboard_service: HabitDashboardService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.birthday_service = birthday_service or BirthdayService(db=db)
        self.email_service = email_service or EmailService(db=db)
        self.opportunity_preference_service = OpportunityPreferenceService(
            db=db
        )
        self.opportunity_preference_service = OpportunityPreferenceService(
            db=db
        )
        self.habit_dashboard_service = (
            habit_dashboard_service or HabitDashboardService(db=db)
        )

    def build_context(
        self,
        *,
        briefing_date: date,
        email_account_ids: list[int] | None = None,
        user_id: int | None = None,
        timezone: str = "UTC",
    ) -> list[DailyBriefingSection]:
        resolved_user_id = user_id or self.settings.default_user_id

        section_builders: list[
            tuple[
                DailyBriefingSectionType,
                Callable[[], DailyBriefingSection],
            ]
        ] = [
            (
                DailyBriefingSectionType.EMAILS,
                lambda: self._email_section(
                    briefing_date=briefing_date,
                    email_account_ids=email_account_ids,
                    user_id=resolved_user_id,
                ),
            ),
            (
                DailyBriefingSectionType.TASKS,
                lambda: self._task_section(
                    briefing_date=briefing_date,
                    user_id=resolved_user_id,
                ),
            ),
            (
                DailyBriefingSectionType.HABITS,
                lambda: self._habit_section(
                    briefing_date=briefing_date,
                    timezone=timezone,
                    user_id=resolved_user_id,
                ),
            ),
            (
                DailyBriefingSectionType.REMINDERS,
                lambda: self._reminder_section(
                    briefing_date=briefing_date,
                    user_id=resolved_user_id,
                ),
            ),
            (
                DailyBriefingSectionType.BIRTHDAYS,
                lambda: self._birthday_section(
                    briefing_date=briefing_date,
                    user_id=resolved_user_id,
                ),
            ),
            (
                DailyBriefingSectionType.WATCHLIST,
                lambda: self._watchlist_section(
                    user_id=resolved_user_id,
                ),
            ),
        ]

        sections: list[DailyBriefingSection] = []

        for section_type, builder in section_builders:
            sections.append(
                self._safe_build_section(
                    section_type=section_type,
                    builder=builder,
                )
            )

        logger.info(
            "Daily briefing context built",
            extra={
                "user_id": resolved_user_id,
                "briefing_date": briefing_date.isoformat(),
                "source_counts": self.source_counts(sections),
            },
        )

        return sections

    def source_counts(
        self,
        sections: list[DailyBriefingSection],
    ) -> dict[str, int]:
        return {
            str(section.section_type): len(section.items)
            for section in sections
        }

    def _safe_build_section(
        self,
        *,
        section_type: DailyBriefingSectionType,
        builder: Callable[[], DailyBriefingSection],
    ) -> DailyBriefingSection:
        try:
            section = builder()
            logger.info(
                "Daily briefing section built",
                extra={
                    "section_type": str(section.section_type),
                    "item_count": len(section.items),
                },
            )
            return section

        except Exception as error:
            logger.exception(
                "Daily briefing section failed",
                extra={"section_type": section_type.value},
            )
            return DailyBriefingSection(
                section_type=section_type,
                title=self._fallback_title(section_type),
                items=[],
                summary=f"{self._fallback_title(section_type)} unavailable.",
            )

    def _email_section(
        self,
        *,
        briefing_date: date,
        email_account_ids: list[int] | None,
        user_id: int,
    ) -> DailyBriefingSection:
        emails = self.email_service.list_daily_briefing_messages(
            email_account_ids=email_account_ids,
            received_after=self._start_of_day_aware(
                briefing_date - timedelta(days=EMAIL_LOOKBACK_DAYS - 1)
            ),
            received_before=self._end_of_day_aware(briefing_date),
            limit=MAX_ITEMS_PER_SECTION,
            user_id=user_id,
        )
        opportunity_preference = (
            self.opportunity_preference_service.get_preference(
                user_id=user_id
            )
        )
        opportunity_preference = (
            self.opportunity_preference_service.get_preference(
                user_id=user_id
            )
        )

        items = [
            DailyBriefingSourceItem(
                source_type=DailyBriefingSectionType.EMAILS,
                source_id=email.id,
                title=email.subject,
                summary=(
                    email.summary
                    or email.snippet
                    or email.importance_reason
                ),
                priority=self._email_priority(
                    importance_score=email.importance_score,
                    is_action_required=email.is_action_required,
                ),
                due_at=email.action_due_at,
                url=email.email_url,
                metadata={
                    "email_account_id": email.email_account_id,
                    "thread_id": email.thread_id,
                    "sender_name": email.sender_name,
                    "sender_email": email.sender_email,
                    "received_at": email.received_at.isoformat(),
                    "category": email.category,
                    "category_confidence": email.category_confidence,
                    "status": email.status,
                    "importance_score": email.importance_score,
                    "importance_reason": email.importance_reason,
                    "selection_reason": (
                        self.opportunity_preference_service.selection_reason(
                            email,
                            opportunity_preference,
                        )
                    ),
                    "matched_interests": (
                        self.opportunity_preference_service.matching_interests(
                            email,
                            opportunity_preference,
                        )
                    ),
                    "selection_reason": (
                        self.opportunity_preference_service.selection_reason(
                            email,
                            opportunity_preference,
                        )
                    ),
                    "matched_interests": (
                        self.opportunity_preference_service.matching_interests(
                            email,
                            opportunity_preference,
                        )
                    ),
                    "is_action_required": email.is_action_required,
                    "has_attachments": email.has_attachments,
                    "attachment_count": email.attachment_count,
                    "provider_labels": email.provider_labels or [],
                    "briefing_kind": daily_briefing_email_kind(email),
                },
            )
            for email in emails
        ]

        return self._build_section(
            section_type=DailyBriefingSectionType.EMAILS,
            title="Important emails and opportunities",
            items=items,
            summary=(
                self._count_summary(
                    count=len(items),
                    singular="important email",
                    plural="important emails",
                )
                if items
                else "No new opportunities today."
            ),
        )

    def _birthday_section(
        self,
        *,
        briefing_date: date,
        user_id: int,
    ) -> DailyBriefingSection:
        birthdays = self.birthday_service.list_upcoming_birthdays(
            as_of_date=briefing_date,
            upcoming_days=7,
            user_id=user_id,
            limit=MAX_ITEMS_PER_SECTION,
        )

        items = [
            DailyBriefingSourceItem(
                source_type=DailyBriefingSectionType.BIRTHDAYS,
                source_id=birthday.id,
                title=birthday.name,
                summary=self._birthday_summary(
                    days_until=birthday.days_until,
                    turning_age=birthday.turning_age,
                ),
                priority=(
                    DailyBriefingPriority.HIGH
                    if birthday.days_until == 0
                    else DailyBriefingPriority.MEDIUM
                ),
                metadata={
                    "next_occurrence": birthday.next_occurrence.isoformat(),
                    "days_until": birthday.days_until,
                    "turning_age": birthday.turning_age,
                    "relationship": birthday.relationship,
                },
            )
            for birthday in birthdays
        ]

        return self._build_section(
            section_type=DailyBriefingSectionType.BIRTHDAYS,
            title="Birthdays",
            items=items,
            summary=self._count_summary(
                count=len(items),
                singular="upcoming birthday",
                plural="upcoming birthdays",
            ),
        )

    def _habit_section(
        self,
        *,
        briefing_date: date,
        timezone: str,
        user_id: int,
    ) -> DailyBriefingSection:
        dashboard = self.habit_dashboard_service.get_dashboard(
            as_of_date=briefing_date,
            user_id=user_id,
        )

        items = [
            DailyBriefingSourceItem(
                source_type=DailyBriefingSectionType.HABITS,
                source_id=item.habit_id,
                title=item.title,
                summary=self._habit_summary(
                    status=str(item.status),
                    current_streak=item.current_streak,
                ),
                priority=self._habit_priority(str(item.status)),
                metadata={
                    "completion_id": item.completion_id,
                    "frequency": item.frequency,
                    "schedule_mode": item.schedule_mode,
                    "status": item.status,
                    "period_start": item.period_start.isoformat(),
                    "period_end": item.period_end.isoformat(),
                    "completion_count": item.completion_count,
                    "target_count": item.target_count,
                    "progress_percentage": item.progress_percentage,
                    "current_streak": item.current_streak,
                    "longest_streak": item.longest_streak,
                    "timezone": item.timezone,
                },
            )
            for item in dashboard.items[:MAX_ITEMS_PER_SECTION]
        ]

        return self._build_section(
            section_type=DailyBriefingSectionType.HABITS,
            title="Habits and streaks",
            items=items,
            summary=(
                f"{dashboard.completed_due} completed, "
                f"{dashboard.pending_due} pending, "
                f"{dashboard.missed_due} missed."
            ),
        )

    def _task_section(
        self,
        *,
        briefing_date: date,
        user_id: int,
    ) -> DailyBriefingSection:
        day_end = self._end_of_day(briefing_date)

        tasks = (
            self.db.query(Task)
            .filter(
                Task.user_id == user_id,
                Task.status != "archived",
                Task.status != "completed",
            )
            .order_by(
                Task.due_date.asc().nullslast(),
                Task.id.asc(),
            )
            .limit(MAX_ITEMS_PER_SECTION)
            .all()
        )

        items = [
            DailyBriefingSourceItem(
                source_type=DailyBriefingSectionType.TASKS,
                source_id=task.id,
                title=task.title,
                summary=task.description,
                priority=self._normalize_priority(task.priority),
                due_at=task.due_date,
                metadata={
                    "status": task.status,
                    "due_today": (
                        task.due_date is not None
                        and task.due_date <= day_end
                    ),
                    "category": task.category,
                },
            )
            for task in tasks
        ]

        return self._build_section(
            section_type=DailyBriefingSectionType.TASKS,
            title="Tasks",
            items=items,
            summary=self._count_summary(
                count=len(items),
                singular="pending task",
                plural="pending tasks",
            ),
        )

    def _reminder_section(
        self,
        *,
        briefing_date: date,
        user_id: int,
    ) -> DailyBriefingSection:
        day_end = self._end_of_day(briefing_date)

        reminders = (
            self.db.query(Reminder)
            .filter(
                Reminder.user_id == user_id,
                Reminder.status == "pending",
                Reminder.due_at <= day_end,
            )
            .order_by(
                Reminder.due_at.asc(),
                Reminder.id.asc(),
            )
            .limit(MAX_ITEMS_PER_SECTION)
            .all()
        )

        items = [
            DailyBriefingSourceItem(
                source_type=DailyBriefingSectionType.REMINDERS,
                source_id=reminder.id,
                title=reminder.title,
                summary=reminder.note,
                priority=self._normalize_priority(reminder.priority),
                due_at=reminder.due_at,
                metadata={
                    "status": reminder.status,
                },
            )
            for reminder in reminders
        ]

        return self._build_section(
            section_type=DailyBriefingSectionType.REMINDERS,
            title="Reminders",
            items=items,
            summary=self._count_summary(
                count=len(items),
                singular="due reminder",
                plural="due reminders",
            ),
        )

    def _watchlist_section(
        self,
        *,
        user_id: int,
    ) -> DailyBriefingSection:
        watchlist_items = (
            self.db.query(WatchlistItem)
            .filter(
                WatchlistItem.user_id == user_id,
                WatchlistItem.status == "pending",
            )
            .order_by(
                WatchlistItem.planned_for.asc().nullslast(),
                WatchlistItem.id.asc(),
            )
            .limit(MAX_ITEMS_PER_SECTION)
            .all()
        )

        items = [
            DailyBriefingSourceItem(
                source_type=DailyBriefingSectionType.WATCHLIST,
                source_id=item.id,
                title=item.title,
                summary=None,
                priority=DailyBriefingPriority.MEDIUM,
                due_at=item.planned_for,
                metadata={
                    "status": item.status,
                    "item_type": item.item_type,
                    "planned_for": (
                        item.planned_for.isoformat()
                        if item.planned_for is not None
                        else None
                    ),
                },
            )
            for item in watchlist_items
        ]

        return self._build_section(
            section_type=DailyBriefingSectionType.WATCHLIST,
            title="Watchlist",
            items=items,
            summary=self._count_summary(
                count=len(items),
                singular="pending watchlist item",
                plural="pending watchlist items",
            ),
        )

    def _build_section(
        self,
        *,
        section_type: DailyBriefingSectionType,
        title: str,
        items: list[DailyBriefingSourceItem],
        summary: str | None,
    ) -> DailyBriefingSection:
        return DailyBriefingSection(
            section_type=section_type,
            title=title,
            items=items,
            summary=summary,
        )

    def _birthday_summary(
        self,
        *,
        days_until: int,
        turning_age: int | None,
    ) -> str:
        age_text = (
            f" Turning {turning_age}."
            if turning_age is not None
            else ""
        )

        if days_until == 0:
            return f"Birthday is today.{age_text}"

        if days_until == 1:
            return f"Birthday is tomorrow.{age_text}"

        return f"Birthday is in {days_until} days.{age_text}"

    def _habit_priority(
        self,
        status: str,
    ) -> DailyBriefingPriority:
        if status == "missed":
            return DailyBriefingPriority.HIGH

        if status == "pending":
            return DailyBriefingPriority.MEDIUM

        return DailyBriefingPriority.LOW

    def _habit_summary(
        self,
        *,
        status: str,
        current_streak: int,
    ) -> str:
        if status == "completed":
            if current_streak > 0:
                return (
                    "Nice work. Completed today, and your "
                    f"{current_streak}-day streak continues."
                )
            return "Nice work. Completed today."

        if status == "pending":
            if current_streak > 0:
                return (
                    "Still open today. Complete it to protect your "
                    f"{current_streak}-day streak."
                )
            return "Still open today."

        if status == "missed":
            return "Missed for this period. You can begin again today."

        if status == "skipped":
            return "Skipped for this period without breaking the streak."

        return status.replace("_", " ").capitalize()

    def _email_priority(
        self,
        *,
        importance_score: int,
        is_action_required: bool,
    ) -> DailyBriefingPriority:
        if is_action_required or importance_score >= 9:
            return DailyBriefingPriority.URGENT

        if importance_score >= 7:
            return DailyBriefingPriority.HIGH

        if importance_score >= 4:
            return DailyBriefingPriority.MEDIUM

        return DailyBriefingPriority.LOW

    def _normalize_priority(
        self,
        value: str | None,
    ) -> DailyBriefingPriority:
        if value is None:
            return DailyBriefingPriority.MEDIUM

        normalized = value.strip().lower()

        if normalized in {
            "low",
            "medium",
            "high",
            "urgent",
        }:
            return DailyBriefingPriority(normalized)

        return DailyBriefingPriority.MEDIUM

    def _count_summary(
        self,
        *,
        count: int,
        singular: str,
        plural: str,
    ) -> str:
        if count == 1:
            return f"1 {singular}."

        return f"{count} {plural}."

    def _fallback_title(
        self,
        section_type: DailyBriefingSectionType,
    ) -> str:
        titles = {
            DailyBriefingSectionType.EMAILS: "Important Emails",
            DailyBriefingSectionType.BIRTHDAYS: "Birthdays",
            DailyBriefingSectionType.HABITS: "Habits",
            DailyBriefingSectionType.TASKS: "Pending Work",
            DailyBriefingSectionType.REMINDERS: "Due Reminders",
            DailyBriefingSectionType.WATCHLIST: "Watchlist",
            DailyBriefingSectionType.MEMORIES: "Memories",
        }

        return titles[section_type]

    def _end_of_day(
        self,
        value: date,
    ) -> datetime:
        return datetime.combine(
            value,
            time(23, 59, 59),
            tzinfo=UTC,
        ).replace(tzinfo=None)

    def _start_of_day(
        self,
        value: date,
    ) -> datetime:
        return datetime.combine(
            value,
            time.min,
            tzinfo=UTC,
        ).replace(tzinfo=None)

    def _start_of_day_aware(
        self,
        value: date,
    ) -> datetime:
        return datetime.combine(
            value,
            time.min,
            tzinfo=UTC,
        )

    def _end_of_day_aware(
        self,
        value: date,
    ) -> datetime:
        return datetime.combine(
            value,
            time(23, 59, 59),
            tzinfo=UTC,
        )
