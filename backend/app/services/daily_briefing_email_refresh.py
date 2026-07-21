from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from backend.app.services.email import EmailService
from backend.app.services.email_provider_registry import EmailProviderRegistry
from backend.app.services.email_sync import EmailSyncService

logger = logging.getLogger(__name__)

DAILY_BRIEFING_SYNC_PAGE_SIZE = 100
DAILY_BRIEFING_SYNC_MAX_PAGES = 5
DAILY_BRIEFING_SYNC_MAX_RETRIES = 2


@dataclass(slots=True)
class DailyBriefingEmailRefreshResult:
    attempted_account_ids: list[int] = field(default_factory=list)
    refreshed_account_ids: list[int] = field(default_factory=list)
    failed_account_ids: list[int] = field(default_factory=list)


class DailyBriefingEmailRefreshService:
    """Refresh selected inboxes without making briefing generation fragile."""

    def __init__(
        self,
        *,
        db: Session,
        email_service: EmailService | None = None,
        provider_registry: EmailProviderRegistry | None = None,
        sync_service: EmailSyncService | None = None,
    ) -> None:
        self.email_service = email_service or EmailService(db=db)
        self.provider_registry = provider_registry or EmailProviderRegistry()
        self.sync_service = sync_service or EmailSyncService(
            db=db,
            email_service=self.email_service,
        )

    def refresh_accounts(
        self,
        *,
        email_account_ids: list[int],
        user_id: int,
    ) -> DailyBriefingEmailRefreshResult:
        result = DailyBriefingEmailRefreshResult()

        for account_id in dict.fromkeys(email_account_ids):
            result.attempted_account_ids.append(account_id)
            account = self.email_service.get_account(
                email_account_id=account_id,
                user_id=user_id,
            )

            if account is None or account.status != "active":
                result.failed_account_ids.append(account_id)
                logger.warning(
                    "Skipped daily briefing email refresh for unavailable account",
                    extra={"email_account_id": account_id, "user_id": user_id},
                )
                continue

            try:
                provider_client = self.provider_registry.get_client(
                    account=account
                )
                self.sync_service.sync_account(
                    email_account_id=account.id,
                    provider_client=provider_client,
                    page_size=DAILY_BRIEFING_SYNC_PAGE_SIZE,
                    max_pages=DAILY_BRIEFING_SYNC_MAX_PAGES,
                    max_retries=DAILY_BRIEFING_SYNC_MAX_RETRIES,
                    user_id=user_id,
                )
            except Exception:
                result.failed_account_ids.append(account.id)
                logger.exception(
                    "Daily briefing email refresh failed; using cached messages",
                    extra={
                        "email_account_id": account.id,
                        "user_id": user_id,
                    },
                )
                continue

            result.refreshed_account_ids.append(account.id)

        return result
