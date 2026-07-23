from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

from backend.app.core.config import Settings, get_settings
from backend.app.db.models import EmailAccount
from backend.app.services.gmail_api_adapter import (
    GmailAPITransport,
    GmailTransportError,
)
from backend.app.services.gmail_oauth import (
    GmailOAuthHTTPClient,
    GmailOAuthTokenExchangeError,
    LocalEncryptedGmailTokenVault,
)

logger = logging.getLogger(__name__)

GMAIL_API_BASE_URL = "https://gmail.googleapis.com/gmail/v1"


class GmailTokenUnavailableError(GmailTransportError):
    pass


@dataclass(slots=True)
class GmailHTTPTransport(GmailAPITransport):
    settings: Settings | None = None
    token_vault: LocalEncryptedGmailTokenVault | None = None
    oauth_client: GmailOAuthHTTPClient | None = None
    client: httpx.Client | None = None
    api_base_url: str = GMAIL_API_BASE_URL

    def __post_init__(self) -> None:
        self.settings = self.settings or get_settings()
        self.token_vault = self.token_vault or LocalEncryptedGmailTokenVault(
            settings=self.settings
        )
        self.oauth_client = self.oauth_client or GmailOAuthHTTPClient(
            settings=self.settings
        )
        self.client = self.client or httpx.Client(timeout=30)

    def list_user_messages(
        self,
        *,
        gmail_user_id: str,
        page_token: str | None,
        max_results: int,
        query: str | None = None,
    ) -> dict[str, Any]:
        account_id = self._account_id_from_gmail_user_id(gmail_user_id)
        url = f"{self.api_base_url}/users/{gmail_user_id}/messages"
        params: dict[str, Any] = {
            "maxResults": max_results,
        }

        if page_token:
            params["pageToken"] = page_token

        if query:
            params["q"] = query

        return self._request_json(
            method="GET",
            url=url,
            account_id=account_id,
            params=params,
        )

    def get_user_message(
        self,
        *,
        gmail_user_id: str,
        message_id: str,
    ) -> dict[str, Any]:
        account_id = self._account_id_from_gmail_user_id(gmail_user_id)
        url = f"{self.api_base_url}/users/{gmail_user_id}/messages/{message_id}"

        return self._request_json(
            method="GET",
            url=url,
            account_id=account_id,
            params={
                "format": "full",
            },
        )

    def list_user_history(
        self,
        *,
        gmail_user_id: str,
        start_history_id: str,
        page_token: str | None,
        max_results: int,
    ) -> dict[str, Any]:
        return self._list_history(
            account_id=self._account_id_from_gmail_user_id(gmail_user_id),
            gmail_user_id=gmail_user_id,
            start_history_id=start_history_id,
            page_token=page_token,
            max_results=max_results,
        )

    def get_user_profile(self, *, gmail_user_id: str) -> dict[str, Any]:
        return self._get_profile(
            account_id=self._account_id_from_gmail_user_id(gmail_user_id),
            gmail_user_id=gmail_user_id,
        )

    def list_account_messages(
        self,
        *,
        account: EmailAccount,
        gmail_user_id: str,
        page_token: str | None,
        max_results: int,
        query: str | None = None,
    ) -> dict[str, Any]:
        url = f"{self.api_base_url}/users/{gmail_user_id}/messages"
        params: dict[str, Any] = {
            "maxResults": max_results,
        }

        if page_token:
            params["pageToken"] = page_token

        if query:
            params["q"] = query

        return self._request_json(
            method="GET",
            url=url,
            account_id=account.id,
            params=params,
        )

    def get_account_message(
        self,
        *,
        account: EmailAccount,
        gmail_user_id: str,
        message_id: str,
    ) -> dict[str, Any]:
        url = f"{self.api_base_url}/users/{gmail_user_id}/messages/{message_id}"

        return self._request_json(
            method="GET",
            url=url,
            account_id=account.id,
            params={
                "format": "full",
            },
        )

    def list_account_history(
        self,
        *,
        account: EmailAccount,
        gmail_user_id: str,
        start_history_id: str,
        page_token: str | None,
        max_results: int,
    ) -> dict[str, Any]:
        return self._list_history(
            account_id=account.id,
            gmail_user_id=gmail_user_id,
            start_history_id=start_history_id,
            page_token=page_token,
            max_results=max_results,
        )

    def get_account_profile(
        self,
        *,
        account: EmailAccount,
        gmail_user_id: str,
    ) -> dict[str, Any]:
        return self._get_profile(
            account_id=account.id,
            gmail_user_id=gmail_user_id,
        )

    def _list_history(
        self,
        *,
        account_id: int | None,
        gmail_user_id: str,
        start_history_id: str,
        page_token: str | None,
        max_results: int,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "startHistoryId": start_history_id,
            "maxResults": max_results,
        }
        if page_token:
            params["pageToken"] = page_token

        return self._request_json(
            method="GET",
            url=f"{self.api_base_url}/users/{gmail_user_id}/history",
            account_id=account_id,
            params=params,
        )

    def _get_profile(
        self,
        *,
        account_id: int | None,
        gmail_user_id: str,
    ) -> dict[str, Any]:
        return self._request_json(
            method="GET",
            url=f"{self.api_base_url}/users/{gmail_user_id}/profile",
            account_id=account_id,
            params={},
        )

    def _request_json(
        self,
        *,
        method: str,
        url: str,
        account_id: int | None,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        access_token = self._access_token(account_id=account_id)
        response = self.client.request(
            method,
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token}",
            },
            params=params,
        )

        if response.status_code == 401 and account_id is not None:
            access_token = self._refresh_access_token(account_id=account_id)
            response = self.client.request(
                method,
                url,
                headers={
                    "Accept": "application/json",
                    "Authorization": f"Bearer {access_token}",
                },
                params=params,
            )

        if response.status_code >= 400:
            raise GmailTransportError(
                self._error_message(response),
                status_code=response.status_code,
                retry_after_seconds=self._retry_after(response),
            )

        return response.json()

    def _access_token(
        self,
        *,
        account_id: int | None,
    ) -> str:
        if account_id is None:
            raise GmailTokenUnavailableError(
                "Gmail account id is required to load OAuth tokens.",
                status_code=401,
            )

        token_bundle = self.token_vault.load_tokens(
            email_account_id=account_id
        )

        if token_bundle is None or not token_bundle.access_token:
            raise GmailTokenUnavailableError(
                "Gmail OAuth token is not available. Reconnect Gmail with "
                "token persistence enabled.",
                status_code=401,
            )

        return token_bundle.access_token

    def _refresh_access_token(
        self,
        *,
        account_id: int,
    ) -> str:
        token_bundle = self.token_vault.load_tokens(email_account_id=account_id)

        if token_bundle is None or not token_bundle.refresh_token:
            raise GmailTokenUnavailableError(
                "Gmail refresh token is not available. Reconnect Gmail.",
                status_code=401,
            )

        try:
            refreshed = self.oauth_client.refresh_access_token(
                refresh_token=token_bundle.refresh_token
            )
        except GmailOAuthTokenExchangeError as error:
            raise GmailTransportError(
                "Gmail authorization expired or was revoked. Reconnect Gmail.",
                status_code=401,
            ) from error

        self.token_vault.store_tokens(
            email_account_id=account_id,
            token_bundle=refreshed,
        )

        return refreshed.access_token

    def _account_id_from_gmail_user_id(
        self,
        gmail_user_id: str,
    ) -> int | None:
        try:
            return int(gmail_user_id)
        except (TypeError, ValueError):
            return None

    def _error_message(
        self,
        response: httpx.Response,
    ) -> str:
        try:
            payload = response.json()
        except ValueError:
            return f"Gmail API request failed: {response.status_code}"

        error = payload.get("error") if isinstance(payload, dict) else None

        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])

        return f"Gmail API request failed: {response.status_code}"

    def _retry_after(
        self,
        response: httpx.Response,
    ) -> float | None:
        value = response.headers.get("Retry-After")

        if value is None:
            return None

        try:
            return float(value)
        except ValueError:
            return None
