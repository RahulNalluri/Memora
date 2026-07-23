from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import DailyBriefing, Notification
from backend.app.schemas.daily_briefing import (
    DailyBriefingSection,
    DailyBriefingStatus,
)
from backend.app.services.action_messages import (
    DAILY_BRIEFING_READY_TITLE,
)
from backend.app.services.daily_briefing import DailyBriefingService
from backend.app.services.daily_briefing_context import (
    DailyBriefingContextService,
)
from backend.app.services.daily_briefing_email_refresh import (
    DailyBriefingEmailRefreshService,
)
from backend.app.services.daily_briefing_generation import (
    DailyBriefingGenerationService,
)
from backend.app.services.daily_briefing_preference import (
    DailyBriefingPreferenceService,
)
from backend.app.services.notification import NotificationService

logger = logging.getLogger(__name__)


class DailyBriefingOrchestratorServiceError(Exception):
    pass


class DailyBriefingContextBuilder(Protocol):
    def build_context(
        self,
        *,
        briefing_date: date,
        email_account_ids: list[int] | None = None,
        user_id: int | None = None,
        timezone: str = "UTC",
    ) -> list[DailyBriefingSection]:
        pass

    def source_counts(
        self,
        sections: list[DailyBriefingSection],
    ) -> dict[str, int]:
        pass


class DailyBriefingTextGenerator(Protocol):
    def generate_briefing_text(
        self,
        *,
        briefing_date: date,
        sections: list[DailyBriefingSection],
    ) -> str:
        pass


class DailyBriefingEmailRefresher(Protocol):
    def refresh_accounts(
        self,
        *,
        email_account_ids: list[int],
        user_id: int,
    ):
        pass


@dataclass(slots=True)
class DailyBriefingRunResult:
    briefing: DailyBriefing
    notification: Notification | None
    created_new_briefing: bool
    reused_existing_briefing: bool = False


class DailyBriefingOrchestratorService:
    def __init__(
        self,
        db: Session,
        briefing_service: DailyBriefingService | None = None,
        context_service: DailyBriefingContextBuilder | None = None,
        generation_service: DailyBriefingTextGenerator | None = None,
        email_refresh_service: DailyBriefingEmailRefresher | None = None,
        notification_service: NotificationService | None = None,
        preference_service: DailyBriefingPreferenceService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.briefing_service = briefing_service or DailyBriefingService(db=db)
        self.context_service = context_service or DailyBriefingContextService(db=db)
        self.generation_service = (
            generation_service or DailyBriefingGenerationService()
        )
        self.email_refresh_service = (
            email_refresh_service
            or DailyBriefingEmailRefreshService(db=db)
        )
        self.notification_service = (
            notification_service or NotificationService(db=db)
        )
        self.preference_service = (
            preference_service or DailyBriefingPreferenceService(db=db)
        )

    def generate_daily_briefing(
        self,
        *,
        briefing_date: date,
        user_id: int | None = None,
        timezone: str = "UTC",
        notification_channel: str = "in_app",
        force_regenerate: bool = False,
    ) -> DailyBriefingRunResult:
        resolved_user_id = user_id or self.settings.default_user_id
        resolved_notification_channel = (
            "browser"
            if notification_channel == "push"
            else notification_channel
        )

        existing = self.briefing_service.get_by_date(
            briefing_date=briefing_date,
            user_id=resolved_user_id,
            include_archived=False,
        )

        if (
            existing is not None
            and existing.status == DailyBriefingStatus.GENERATED.value
            and not force_regenerate
        ):
            logger.info(
                "Daily briefing already generated; reusing existing briefing",
                extra={
                    "briefing_id": existing.id,
                    "user_id": resolved_user_id,
                    "briefing_date": briefing_date.isoformat(),
                },
            )

            return DailyBriefingRunResult(
                briefing=existing,
                notification=None,
                created_new_briefing=False,
                reused_existing_briefing=True,
            )

        preference = self.preference_service.get_preference(
            user_id=resolved_user_id
        )
        selected_email_account_ids = (
            [
                account.id
                for account in preference.selected_email_accounts
            ]
            if preference is not None
            else None
        )

        email_refresh_result = None
        if selected_email_account_ids:
            email_refresh_result = self.email_refresh_service.refresh_accounts(
                email_account_ids=selected_email_account_ids,
                user_id=resolved_user_id,
            )

        email_refresh_metadata = (
            {
                "attempted_account_ids": (
                    email_refresh_result.attempted_account_ids
                ),
                "refreshed_account_ids": (
                    email_refresh_result.refreshed_account_ids
                ),
                "failed_account_ids": email_refresh_result.failed_account_ids,
            }
            if email_refresh_result is not None
            else {
                "attempted_account_ids": [],
                "refreshed_account_ids": [],
                "failed_account_ids": [],
            }
        )

        sections = self.context_service.build_context(
            briefing_date=briefing_date,
            email_account_ids=selected_email_account_ids,
            user_id=resolved_user_id,
            timezone=timezone,
        )
        source_counts = self.context_service.source_counts(sections)

        created_new = False
        briefing = existing

        if briefing is None:
            briefing = self.briefing_service.create_draft(
                briefing_date=briefing_date,
                sections=sections,
                source_counts=source_counts,
                briefing_metadata={
                    "timezone": timezone,
                    "source": "daily_briefing_orchestrator",
                    "email_refresh": email_refresh_metadata,
                },
                user_id=resolved_user_id,
            )
            created_new = True

        try:
            generated_text = self.generation_service.generate_briefing_text(
                briefing_date=briefing_date,
                sections=sections,
            )

            generated = self.briefing_service.mark_generated(
                briefing_id=briefing.id,
                generated_text=generated_text,
                sections=sections,
                source_counts=source_counts,
                briefing_metadata={
                    **(briefing.briefing_metadata or {}),
                    "timezone": timezone,
                    "source": "daily_briefing_orchestrator",
                    "force_regenerate": force_regenerate,
                    "email_refresh": email_refresh_metadata,
                },
                user_id=resolved_user_id,
            )

            notification = self.notification_service.create_notification(
                title=DAILY_BRIEFING_READY_TITLE,
                message=(
                    f"Your daily briefing for "
                    f"{briefing_date.isoformat()} is ready."
                ),
                notification_type="daily_briefing",
                notification_channel=resolved_notification_channel,
                priority="medium",
                notification_metadata={
                    "briefing_id": generated.id,
                    "briefing_date": briefing_date.isoformat(),
                    "requested_channel": notification_channel,
                },
                user_id=resolved_user_id,
            )

            logger.info(
                "Daily briefing orchestration completed",
                extra={
                    "briefing_id": generated.id,
                    "user_id": resolved_user_id,
                    "briefing_date": briefing_date.isoformat(),
                    "created_new_briefing": created_new,
                    "notification_id": notification.id,
                },
            )

            return DailyBriefingRunResult(
                briefing=generated,
                notification=notification,
                created_new_briefing=created_new,
                reused_existing_briefing=False,
            )

        except Exception as error:
            try:
                failed = self.briefing_service.mark_failed(
                    briefing_id=briefing.id,
                    error_message=str(error),
                    user_id=resolved_user_id,
                )
            except Exception:
                logger.exception(
                    "Failed to mark daily briefing as failed",
                    extra={
                        "briefing_id": briefing.id,
                        "user_id": resolved_user_id,
                        "briefing_date": briefing_date.isoformat(),
                    },
                )
                raise error

            logger.exception(
                "Daily briefing orchestration failed",
                extra={
                    "briefing_id": failed.id,
                    "user_id": resolved_user_id,
                    "briefing_date": briefing_date.isoformat(),
                },
            )

            return DailyBriefingRunResult(
                briefing=failed,
                notification=None,
                created_new_briefing=created_new,
                reused_existing_briefing=False,
            )
