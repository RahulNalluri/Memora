from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from backend.app.db.models import EmailAccount
from backend.app.services.email_sync import (
    EmailIncrementalSyncCursorExpiredError,
    EmailProviderMessageNotFoundError,
    EmailProviderRetryableError,
    EmailProviderSyncError,
)

logger = logging.getLogger(__name__)

RETRYABLE_GMAIL_STATUS_CODES = {408, 429, 500, 502, 503, 504}
REQUIRED_GMAIL_SCOPES = {
    "https://www.googleapis.com/auth/gmail.readonly",
}


class GmailAPIAdapterError(Exception):
    pass


class GmailAuthNotConfiguredError(GmailAPIAdapterError):
    pass


class GmailScopeMissingError(GmailAPIAdapterError):
    pass


class GmailTransportError(GmailAPIAdapterError):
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


class GmailAPITransport(Protocol):
    def list_user_messages(
        self,
        *,
        gmail_user_id: str,
        page_token: str | None,
        max_results: int,
        query: str | None = None,
    ) -> dict[str, Any]:
        pass

    def get_user_message(
        self,
        *,
        gmail_user_id: str,
        message_id: str,
    ) -> dict[str, Any]:
        pass

    def list_user_history(
        self,
        *,
        gmail_user_id: str,
        start_history_id: str,
        page_token: str | None,
        max_results: int,
    ) -> dict[str, Any]:
        pass

    def get_user_profile(
        self,
        *,
        gmail_user_id: str,
    ) -> dict[str, Any]:
        pass


@dataclass(slots=True)
class GmailAPIAdapter:
    transport: GmailAPITransport | None = None
    default_gmail_user_id: str = "me"
    validate_scopes: bool = True

    def list_messages(
        self,
        *,
        account: EmailAccount,
        page_token: str | None,
        max_results: int,
        query: str | None = None,
    ) -> dict[str, Any]:
        transport = self._ready_transport(account=account)
        gmail_user_id = self._gmail_user_id(account)

        try:
            if hasattr(transport, "list_account_messages"):
                return transport.list_account_messages(
                    account=account,
                    gmail_user_id=gmail_user_id,
                    page_token=page_token,
                    max_results=max_results,
                    query=query,
                )

            return transport.list_user_messages(
                gmail_user_id=gmail_user_id,
                page_token=page_token,
                max_results=max_results,
                query=query,
            )
        except GmailTransportError as error:
            self._raise_provider_error(
                error=error,
                operation="list_messages",
                account=account,
            )
        except Exception as error:
            logger.exception(
                "Gmail list messages failed",
                extra={"email_account_id": account.id},
            )
            raise EmailProviderSyncError("Gmail list messages failed.") from error

    def get_message(
        self,
        *,
        account: EmailAccount,
        message_id: str,
    ) -> dict[str, Any]:
        transport = self._ready_transport(account=account)
        gmail_user_id = self._gmail_user_id(account)

        try:
            if hasattr(transport, "get_account_message"):
                return transport.get_account_message(
                    account=account,
                    gmail_user_id=gmail_user_id,
                    message_id=message_id,
                )

            return transport.get_user_message(
                gmail_user_id=gmail_user_id,
                message_id=message_id,
            )
        except GmailTransportError as error:
            self._raise_provider_error(
                error=error,
                operation="get_message",
                account=account,
                message_id=message_id,
            )
        except Exception as error:
            logger.exception(
                "Gmail get message failed",
                extra={
                    "email_account_id": account.id,
                    "gmail_message_id": message_id,
                },
            )
            raise EmailProviderSyncError("Gmail get message failed.") from error

    def list_history(
        self,
        *,
        account: EmailAccount,
        start_history_id: str,
        page_token: str | None,
        max_results: int,
    ) -> dict[str, Any]:
        transport = self._ready_transport(account=account)
        gmail_user_id = self._gmail_user_id(account)

        try:
            if hasattr(transport, "list_account_history"):
                return transport.list_account_history(
                    account=account,
                    gmail_user_id=gmail_user_id,
                    start_history_id=start_history_id,
                    page_token=page_token,
                    max_results=max_results,
                )

            return transport.list_user_history(
                gmail_user_id=gmail_user_id,
                start_history_id=start_history_id,
                page_token=page_token,
                max_results=max_results,
            )
        except GmailTransportError as error:
            self._raise_provider_error(
                error=error,
                operation="list_history",
                account=account,
            )
        except Exception as error:
            logger.exception(
                "Gmail history listing failed",
                extra={"email_account_id": account.id},
            )
            raise EmailProviderSyncError("Gmail history listing failed.") from error

    def get_profile(self, *, account: EmailAccount) -> dict[str, Any]:
        transport = self._ready_transport(account=account)
        gmail_user_id = self._gmail_user_id(account)

        try:
            if hasattr(transport, "get_account_profile"):
                return transport.get_account_profile(
                    account=account,
                    gmail_user_id=gmail_user_id,
                )

            return transport.get_user_profile(gmail_user_id=gmail_user_id)
        except GmailTransportError as error:
            self._raise_provider_error(
                error=error,
                operation="get_profile",
                account=account,
            )
        except Exception as error:
            logger.exception(
                "Gmail profile fetch failed",
                extra={"email_account_id": account.id},
            )
            raise EmailProviderSyncError("Gmail profile fetch failed.") from error

    def _ready_transport(
        self,
        *,
        account: EmailAccount,
    ) -> GmailAPITransport:
        if self.transport is None:
            raise EmailProviderSyncError(
                "Gmail auth is not configured. Connect a Gmail account before syncing."
            )

        self._validate_scopes(account=account)

        return self.transport

    def _validate_scopes(
        self,
        *,
        account: EmailAccount,
    ) -> None:
        if not self.validate_scopes:
            return

        metadata = dict(account.provider_metadata or {})
        granted_scopes = {
            str(scope).strip()
            for scope in metadata.get("gmail_scopes", [])
            if str(scope).strip()
        }

        missing_scopes = REQUIRED_GMAIL_SCOPES - granted_scopes

        if missing_scopes:
            raise EmailProviderSyncError(
                "Gmail account is missing required read-only scope."
            )

    def _gmail_user_id(
        self,
        account: EmailAccount,
    ) -> str:
        metadata = dict(account.provider_metadata or {})
        value = metadata.get("gmail_user_id") or self.default_gmail_user_id
        gmail_user_id = str(value).strip()

        return gmail_user_id or self.default_gmail_user_id

    def _raise_provider_error(
        self,
        *,
        error: GmailTransportError,
        operation: str,
        account: EmailAccount,
        message_id: str | None = None,
    ) -> None:
        log_extra = {
            "email_account_id": account.id,
            "operation": operation,
            "status_code": error.status_code,
            "retry_after_seconds": error.retry_after_seconds,
        }

        if message_id is not None:
            log_extra["gmail_message_id"] = message_id

        if error.status_code in RETRYABLE_GMAIL_STATUS_CODES:
            logger.warning(
                "Retryable Gmail transport error",
                extra=log_extra,
            )
            raise EmailProviderRetryableError(
                str(error),
                status_code=error.status_code,
                retry_after_seconds=error.retry_after_seconds,
            ) from error

        if operation == "list_history" and error.status_code == 404:
            raise EmailIncrementalSyncCursorExpiredError(
                "Gmail history cursor expired; a full sync is required."
            ) from error

        if operation == "get_message" and error.status_code == 404:
            logger.info(
                "Gmail message disappeared before it could be fetched",
                extra=log_extra,
            )
            raise EmailProviderMessageNotFoundError(str(error)) from error

        logger.exception(
            "Non-retryable Gmail transport error",
            extra=log_extra,
        )
        raise EmailProviderSyncError(str(error)) from error
