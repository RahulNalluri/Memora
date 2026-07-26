from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Callable, Protocol

from sqlalchemy.orm import Session

from backend.app.db.models import EmailAccount
from backend.app.services.email import (
    BulkEmailUpsertFailure,
    EmailAccountNotFoundError,
    EmailService,
)

logger = logging.getLogger(__name__)

DEFAULT_EMAIL_SYNC_PAGE_SIZE = 100
MAX_EMAIL_SYNC_PAGE_SIZE = 500
DEFAULT_EMAIL_SYNC_MAX_PAGES = 100
DEFAULT_EMAIL_SYNC_MAX_RETRIES = 3
DEFAULT_EMAIL_SYNC_RETRY_BASE_SECONDS = 0.5
RETRYABLE_PROVIDER_STATUS_CODES = {408, 425, 429, 500, 502, 503, 504}


class EmailSyncServiceError(Exception):
    pass


class EmailSyncAccountNotReadyError(EmailSyncServiceError):
    pass


class EmailProviderSyncError(EmailSyncServiceError):
    pass


class EmailIncrementalSyncCursorExpiredError(EmailProviderSyncError):
    pass


class EmailProviderMessageNotFoundError(EmailProviderSyncError):
    pass


class EmailSyncCancelledError(EmailSyncServiceError):
    pass


class EmailProviderRetryableError(EmailProviderSyncError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


@dataclass(slots=True)
class EmailSyncMessagePayload:
    external_message_id: str
    subject: str
    sender_email: str
    received_at: datetime

    thread_id: str | None = None
    sender_name: str | None = None
    category: str = "other"
    category_confidence: float | None = None
    status: str = "unread"
    importance_score: int = 0
    importance_reason: str | None = None
    is_action_required: bool = False
    action_due_at: datetime | None = None
    summary: str | None = None
    snippet: str | None = None
    email_url: str | None = None
    has_attachments: bool = False
    attachment_count: int = 0
    provider_labels: list[str] = field(default_factory=list)
    email_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EmailProviderFetchRequest:
    account: EmailAccount
    since: datetime | None
    page_token: str | None
    sync_token: str | None
    limit: int


@dataclass(slots=True)
class EmailProviderFetchResult:
    messages: list[EmailSyncMessagePayload]
    next_page_token: str | None = None
    sync_token: str | None = None
    deleted_external_message_ids: list[str] = field(default_factory=list)
    sync_metadata: dict[str, Any] = field(default_factory=dict)
    provider_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EmailSyncFailure:
    external_message_id: str | None
    error_message: str


@dataclass(slots=True)
class EmailSyncResult:
    email_account_id: int
    user_id: int
    started_at: datetime
    finished_at: datetime | None = None
    total_messages: int = 0
    inserted_count: int = 0
    updated_count: int = 0
    skipped_count: int = 0
    deleted_count: int = 0
    page_count: int = 0
    retry_count: int = 0
    next_page_token: str | None = None
    sync_token: str | None = None
    failed_messages: list[EmailSyncFailure] = field(default_factory=list)
    sync_metadata: dict[str, Any] = field(default_factory=dict)
    provider_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def failed_count(self) -> int:
        return len(self.failed_messages)

    @property
    def success_count(self) -> int:
        return self.inserted_count + self.updated_count

    @property
    def completed_successfully(self) -> bool:
        return self.failed_count == 0


class EmailProviderClient(Protocol):
    def fetch_messages(
        self,
        request: EmailProviderFetchRequest,
    ) -> EmailProviderFetchResult:
        pass


class EmailSyncService:
    def __init__(
        self,
        db: Session,
        email_service: EmailService | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.db = db
        self.email_service = email_service or EmailService(db=db)
        self.sleep = sleep

    def sync_account(
        self,
        *,
        email_account_id: int,
        provider_client: EmailProviderClient,
        user_id: int | None = None,
        since: datetime | None = None,
        page_size: int = DEFAULT_EMAIL_SYNC_PAGE_SIZE,
        max_pages: int = DEFAULT_EMAIL_SYNC_MAX_PAGES,
        max_retries: int = DEFAULT_EMAIL_SYNC_MAX_RETRIES,
        force_full_sync: bool = False,
        cancellation_check: Callable[[], bool] | None = None,
    ) -> EmailSyncResult:
        account = self.email_service.get_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if account is None:
            raise EmailAccountNotFoundError(
                f"Email account not found: {email_account_id}"
            )

        self._ensure_account_can_sync(account)

        resolved_page_size = self._normalize_page_size(page_size)
        resolved_max_pages = self._normalize_max_pages(max_pages)
        resolved_max_retries = self._normalize_max_retries(max_retries)
        existing_sync_metadata = dict(account.sync_metadata or {})
        page_token = self._optional_string(
            existing_sync_metadata.get("next_page_token")
        )
        sync_token = self._optional_string(
            existing_sync_metadata.get("sync_cursor")
        )
        if force_full_sync:
            page_token = None
            sync_token = None
            existing_sync_metadata.pop("next_page_token", None)
            existing_sync_metadata.pop("sync_cursor", None)
            existing_sync_metadata.pop("sync_since", None)
        resolved_since = self._resolve_sync_since(
            requested_since=since,
            account_last_synced_at=account.last_synced_at,
            sync_metadata=existing_sync_metadata,
            page_token=page_token,
            sync_token=sync_token,
        )

        result = EmailSyncResult(
            email_account_id=account.id,
            user_id=account.user_id,
            started_at=datetime.now(UTC),
            next_page_token=page_token,
            sync_token=sync_token,
            sync_metadata=existing_sync_metadata,
            provider_metadata=dict(account.provider_metadata or {}),
        )

        logger.info(
            "Email sync started",
            extra={
                "email_account_id": account.id,
                "user_id": account.user_id,
                "provider": account.provider,
                "page_size": resolved_page_size,
                "max_pages": resolved_max_pages,
            },
        )

        while result.page_count < resolved_max_pages:
            self._raise_if_cancelled(cancellation_check)

            try:
                fetch_result = self._fetch_page_with_retry(
                    provider_client=provider_client,
                    request=EmailProviderFetchRequest(
                        account=account,
                        since=resolved_since,
                        page_token=page_token,
                        sync_token=sync_token,
                        limit=resolved_page_size,
                    ),
                    max_retries=resolved_max_retries,
                    result=result,
                )
            except EmailIncrementalSyncCursorExpiredError:
                if result.page_count or not sync_token:
                    raise

                logger.warning(
                    "Email incremental cursor expired; starting full sync",
                    extra={"email_account_id": account.id},
                )
                page_token = None
                sync_token = None
                resolved_since = since
                result.next_page_token = None
                result.sync_token = None
                result.sync_metadata.pop("next_page_token", None)
                result.sync_metadata.pop("sync_cursor", None)
                result.sync_metadata.pop("sync_since", None)
                continue

            result.page_count += 1
            self._merge_provider_state(
                result=result,
                fetch_result=fetch_result,
            )

            self._bulk_sync_messages(
                account=account,
                payloads=fetch_result.messages,
                result=result,
            )

            if fetch_result.deleted_external_message_ids:
                result.deleted_count += (
                    self.email_service.archive_messages_by_external_ids(
                        email_account_id=account.id,
                        external_message_ids=(
                            fetch_result.deleted_external_message_ids
                        ),
                        user_id=account.user_id,
                    )
                )

            page_token = fetch_result.next_page_token
            sync_token = fetch_result.sync_token or sync_token
            result.next_page_token = page_token
            result.sync_token = sync_token

            if not page_token:
                break

        if result.next_page_token:
            result.sync_metadata["next_page_token"] = result.next_page_token
            if resolved_since is not None and not result.sync_token:
                result.sync_metadata["sync_since"] = resolved_since.isoformat()
        else:
            result.sync_metadata.pop("next_page_token", None)
            result.sync_metadata.pop("sync_since", None)

        if result.sync_token:
            result.sync_metadata["sync_cursor"] = result.sync_token
        else:
            result.sync_metadata.pop("sync_cursor", None)

        result.finished_at = datetime.now(UTC)

        self.email_service.update_account_sync_state(
            email_account_id=account.id,
            sync_metadata=result.sync_metadata,
            provider_metadata=result.provider_metadata,
            last_synced_at=result.finished_at,
            user_id=account.user_id,
        )

        logger.info(
            "Email sync completed",
            extra={
                "email_account_id": account.id,
                "user_id": account.user_id,
                "total_messages": result.total_messages,
                "inserted_count": result.inserted_count,
                "updated_count": result.updated_count,
                "skipped_count": result.skipped_count,
                "failed_count": result.failed_count,
                "deleted_count": result.deleted_count,
                "page_count": result.page_count,
                "retry_count": result.retry_count,
            },
        )

        return result

    def _resolve_sync_since(
        self,
        *,
        requested_since: datetime | None,
        account_last_synced_at: datetime | None,
        sync_metadata: dict[str, Any],
        page_token: str | None,
        sync_token: str | None,
    ) -> datetime | None:
        if sync_token:
            return None

        if page_token:
            stored_since = self._optional_string(sync_metadata.get("sync_since"))
            if stored_since:
                try:
                    parsed = datetime.fromisoformat(stored_since)
                except ValueError:
                    logger.warning("Ignoring invalid stored email sync date")
                else:
                    return self._as_aware_utc(parsed)

        return requested_since or self._as_aware_utc(account_last_synced_at)

    def _fetch_page_with_retry(
        self,
        *,
        provider_client: EmailProviderClient,
        request: EmailProviderFetchRequest,
        max_retries: int,
        result: EmailSyncResult,
    ) -> EmailProviderFetchResult:
        attempt = 0

        while True:
            try:
                return provider_client.fetch_messages(request)

            except EmailProviderRetryableError as error:
                if attempt >= max_retries:
                    logger.exception(
                        "Email provider retry limit reached",
                        extra={
                            "email_account_id": request.account.id,
                            "status_code": error.status_code,
                            "attempts": attempt + 1,
                        },
                    )
                    raise EmailProviderSyncError(
                        "Email provider fetch failed after retries."
                    ) from error

                delay_seconds = self._retry_delay_seconds(
                    attempt=attempt,
                    error=error,
                )
                attempt += 1
                result.retry_count += 1

                logger.warning(
                    "Email provider fetch retry scheduled",
                    extra={
                        "email_account_id": request.account.id,
                        "status_code": error.status_code,
                        "attempt": attempt,
                        "delay_seconds": delay_seconds,
                    },
                )
                self.sleep(delay_seconds)

            except EmailProviderSyncError:
                raise

            except Exception as error:
                logger.exception(
                    "Email provider fetch failed",
                    extra={
                        "email_account_id": request.account.id,
                    },
                )
                raise EmailProviderSyncError(
                    "Email provider fetch failed."
                ) from error

    def _bulk_sync_messages(
        self,
        *,
        account: EmailAccount,
        payloads: list[EmailSyncMessagePayload],
        result: EmailSyncResult,
    ) -> None:
        if not payloads:
            return

        bulk_result = self.email_service.bulk_upsert_messages(
            email_account_id=account.id,
            message_payloads=[
                self._payload_to_message_data(payload)
                for payload in payloads
            ],
            user_id=account.user_id,
        )

        result.total_messages += len(payloads)
        result.inserted_count += bulk_result.inserted_count
        result.updated_count += bulk_result.updated_count
        result.skipped_count += bulk_result.failed_count

        for failure in bulk_result.failures:
            result.failed_messages.append(
                self._to_sync_failure(failure)
            )

            logger.warning(
                "Email sync skipped invalid message",
                extra={
                    "email_account_id": account.id,
                    "external_message_id": failure.external_message_id,
                    "error": failure.error_message,
                },
            )

    def _payload_to_message_data(
        self,
        payload: EmailSyncMessagePayload,
    ) -> dict[str, Any]:
        return {
            "external_message_id": payload.external_message_id,
            "thread_id": payload.thread_id,
            "subject": payload.subject,
            "sender_name": payload.sender_name,
            "sender_email": payload.sender_email,
            "received_at": payload.received_at,
            "category": payload.category,
            "category_confidence": payload.category_confidence,
            "status": payload.status,
            "importance_score": payload.importance_score,
            "importance_reason": payload.importance_reason,
            "is_action_required": payload.is_action_required,
            "action_due_at": payload.action_due_at,
            "summary": payload.summary,
            "snippet": payload.snippet,
            "email_url": payload.email_url,
            "has_attachments": payload.has_attachments,
            "attachment_count": payload.attachment_count,
            "provider_labels": payload.provider_labels,
            "email_metadata": payload.email_metadata,
        }

    def _to_sync_failure(
        self,
        failure: BulkEmailUpsertFailure,
    ) -> EmailSyncFailure:
        return EmailSyncFailure(
            external_message_id=failure.external_message_id,
            error_message=failure.error_message,
        )

    def _merge_provider_state(
        self,
        *,
        result: EmailSyncResult,
        fetch_result: EmailProviderFetchResult,
    ) -> None:
        result.sync_metadata.update(fetch_result.sync_metadata or {})
        result.provider_metadata.update(fetch_result.provider_metadata or {})

    def _ensure_account_can_sync(self, account: EmailAccount) -> None:
        if account.status != "active":
            raise EmailSyncAccountNotReadyError(
                "Only active email accounts can be synced."
            )

    def _normalize_page_size(self, page_size: int) -> int:
        if page_size < 1:
            return 1

        if page_size > MAX_EMAIL_SYNC_PAGE_SIZE:
            return MAX_EMAIL_SYNC_PAGE_SIZE

        return page_size

    def _normalize_max_pages(self, max_pages: int) -> int:
        if max_pages < 1:
            return 1

        return max_pages

    def _normalize_max_retries(self, max_retries: int) -> int:
        if max_retries < 0:
            return 0

        return max_retries

    def _retry_delay_seconds(
        self,
        *,
        attempt: int,
        error: EmailProviderRetryableError,
    ) -> float:
        if error.retry_after_seconds is not None:
            return max(error.retry_after_seconds, 0)

        return DEFAULT_EMAIL_SYNC_RETRY_BASE_SECONDS * (2**attempt)

    def _raise_if_cancelled(
        self,
        cancellation_check: Callable[[], bool] | None,
    ) -> None:
        if cancellation_check is not None and cancellation_check():
            raise EmailSyncCancelledError("Email sync was cancelled.")

    def _as_aware_utc(self, value: datetime | None) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)

        return value.astimezone(UTC)

    def _safe_external_id(
        self,
        payload: EmailSyncMessagePayload,
    ) -> str | None:
        return getattr(payload, "external_message_id", None)

    def _optional_string(self, value: Any) -> str | None:
        if value is None:
            return None

        normalized = str(value).strip()
        return normalized or None
