from __future__ import annotations

import json
import logging
import secrets
import base64
import hashlib
import hmac
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from backend.app.core.config import Settings, get_settings
from backend.app.db.models import EmailAccount
from backend.app.services.email import (
    DuplicateEmailAccountError,
    EmailService,
)

logger = logging.getLogger(__name__)

GMAIL_OAUTH_STATE_MAX_AGE_SECONDS = 600
GMAIL_OAUTH_STATE_SALT = "memora-gmail-oauth-state"


class GmailOAuthError(Exception):
    pass


class GmailOAuthConfigError(GmailOAuthError):
    pass


class GmailOAuthStateError(GmailOAuthError):
    pass


class GmailOAuthTokenExchangeError(GmailOAuthError):
    pass


class GmailOAuthUserInfoError(GmailOAuthError):
    pass


class GmailOAuthTokenStorageError(GmailOAuthError):
    pass


class GmailOAuthTokenRevokeError(GmailOAuthError):
    pass


@dataclass(slots=True)
class GmailOAuthStateResult:
    authorization_url: str
    state: str
    expires_in_seconds: int


@dataclass(slots=True)
class GmailTokenBundle:
    access_token: str
    refresh_token: str | None
    expires_in: int | None
    scope: str | None
    token_type: str | None
    id_token: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "GmailTokenBundle":
        access_token = str(payload.get("access_token") or "").strip()

        if not access_token:
            raise GmailOAuthTokenExchangeError(
                "Google OAuth response did not include an access token."
            )

        refresh_token = payload.get("refresh_token")
        scope = payload.get("scope")
        token_type = payload.get("token_type")
        id_token = payload.get("id_token")

        return cls(
            access_token=access_token,
            refresh_token=str(refresh_token).strip() if refresh_token else None,
            expires_in=payload.get("expires_in"),
            scope=str(scope).strip() if scope else None,
            token_type=str(token_type).strip() if token_type else None,
            id_token=str(id_token).strip() if id_token else None,
        )

    @classmethod
    def from_stored_payload(
        cls,
        payload: dict[str, Any],
    ) -> "GmailTokenBundle":
        return cls(
            access_token=str(payload.get("access_token") or "").strip(),
            refresh_token=(
                str(payload.get("refresh_token")).strip()
                if payload.get("refresh_token")
                else None
            ),
            expires_in=payload.get("expires_in"),
            scope=(
                str(payload.get("scope")).strip()
                if payload.get("scope")
                else None
            ),
            token_type=(
                str(payload.get("token_type")).strip()
                if payload.get("token_type")
                else None
            ),
            id_token=(
                str(payload.get("id_token")).strip()
                if payload.get("id_token")
                else None
            ),
        )


@dataclass(slots=True)
class GmailOAuthUserInfo:
    email: str
    verified_email: bool
    google_user_id: str | None = None


@dataclass(slots=True)
class GmailOAuthCallbackResult:
    account: EmailAccount
    token_persisted: bool


@dataclass(slots=True)
class GmailOAuthDisconnectResult:
    account: EmailAccount
    remote_revoked: bool
    local_tokens_deleted: bool
    deleted_messages_count: int


class GmailOAuthHTTPClient:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.client = client or httpx.Client(timeout=30)

    def exchange_code_for_tokens(
        self,
        *,
        code: str,
    ) -> GmailTokenBundle:
        self._require_config()

        response = self.client.post(
            self.settings.gmail_oauth_token_url,
            data={
                "code": code,
                "client_id": self.settings.gmail_oauth_client_id,
                "client_secret": self.settings.gmail_oauth_client_secret,
                "redirect_uri": self.settings.gmail_oauth_redirect_uri,
                "grant_type": "authorization_code",
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise GmailOAuthTokenExchangeError(
                "Google OAuth token exchange failed: "
                f"{error.response.status_code}"
            ) from error

        return GmailTokenBundle.from_payload(response.json())

    def fetch_user_info(
        self,
        *,
        access_token: str,
    ) -> GmailOAuthUserInfo:
        response = self.client.get(
            self.settings.gmail_oauth_userinfo_url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token}",
            },
        )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise GmailOAuthUserInfoError(
                "Google user info request failed: "
                f"{error.response.status_code}"
            ) from error

        payload = response.json()
        email = str(payload.get("email") or "").strip().lower()

        if not email:
            raise GmailOAuthUserInfoError(
                "Google user info response did not include an email address."
            )

        return GmailOAuthUserInfo(
            email=email,
            verified_email=bool(payload.get("verified_email", False)),
            google_user_id=(
                str(payload.get("id")).strip()
                if payload.get("id") is not None
                else None
            ),
        )

    def refresh_access_token(
        self,
        *,
        refresh_token: str,
    ) -> GmailTokenBundle:
        self._require_config()

        response = self.client.post(
            self.settings.gmail_oauth_token_url,
            data={
                "client_id": self.settings.gmail_oauth_client_id,
                "client_secret": self.settings.gmail_oauth_client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise GmailOAuthTokenExchangeError(
                "Google OAuth token refresh failed: "
                f"{error.response.status_code}"
            ) from error

        payload = response.json()
        payload["refresh_token"] = payload.get("refresh_token") or refresh_token

        return GmailTokenBundle.from_payload(payload)

    def revoke_token(
        self,
        *,
        token: str,
    ) -> bool:
        self._require_config()

        normalized_token = token.strip()

        if not normalized_token:
            return False

        response = self.client.post(
            self.settings.gmail_oauth_revoke_url,
            data={"token": normalized_token},
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )

        if response.status_code == 200:
            return True

        if response.status_code == 400:
            logger.warning(
                "Google OAuth token revoke returned invalid token",
                extra={"status_code": response.status_code},
            )
            return False

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise GmailOAuthTokenRevokeError(
                "Google OAuth token revoke failed: "
                f"{error.response.status_code}"
            ) from error

        return True

    def close(self) -> None:
        self.client.close()

    def _require_config(self) -> None:
        if (
            not self.settings.gmail_oauth_client_id
            or not self.settings.gmail_oauth_client_secret
        ):
            raise GmailOAuthConfigError(
                "Gmail OAuth client ID and client secret must be configured."
            )


class LocalEncryptedGmailTokenVault:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()

    def store_tokens(
        self,
        *,
        email_account_id: int,
        token_bundle: GmailTokenBundle,
    ) -> None:
        if not self.settings.gmail_oauth_persist_tokens:
            return

        token_dir = Path(self.settings.gmail_oauth_token_dir)
        token_dir.mkdir(parents=True, exist_ok=True)

        payload = {
            "access_token": token_bundle.access_token,
            "refresh_token": token_bundle.refresh_token,
            "expires_in": token_bundle.expires_in,
            "scope": token_bundle.scope,
            "token_type": token_bundle.token_type,
            "id_token": token_bundle.id_token,
            "stored_at": datetime.now(UTC).isoformat(),
        }

        encrypted = self._fernet().encrypt(
            json.dumps(payload).encode("utf-8")
        )
        token_path = token_dir / f"gmail_account_{email_account_id}.token"
        token_path.write_bytes(encrypted)

    def load_tokens(
        self,
        *,
        email_account_id: int,
    ) -> GmailTokenBundle | None:
        if not self.settings.gmail_oauth_persist_tokens:
            return None

        token_path = (
            Path(self.settings.gmail_oauth_token_dir)
            / f"gmail_account_{email_account_id}.token"
        )

        if not token_path.exists():
            return None

        try:
            decrypted = self._fernet().decrypt(token_path.read_bytes())
        except InvalidToken as error:
            raise GmailOAuthTokenStorageError(
                "Stored Gmail OAuth token could not be decrypted."
            ) from error

        return GmailTokenBundle.from_stored_payload(
            json.loads(decrypted.decode("utf-8"))
        )

    def delete_tokens(
        self,
        *,
        email_account_id: int,
    ) -> bool:
        if not self.settings.gmail_oauth_persist_tokens:
            return False

        token_path = (
            Path(self.settings.gmail_oauth_token_dir)
            / f"gmail_account_{email_account_id}.token"
        )

        if not token_path.exists():
            return False

        token_path.unlink()
        return True

    def _fernet(self) -> Fernet:
        key = self.settings.gmail_oauth_token_encryption_key

        if not key:
            raise GmailOAuthTokenStorageError(
                "GMAIL_OAUTH_TOKEN_ENCRYPTION_KEY is required when token "
                "persistence is enabled."
            )

        try:
            return Fernet(key.encode("utf-8"))
        except Exception as error:
            raise GmailOAuthTokenStorageError(
                "GMAIL_OAUTH_TOKEN_ENCRYPTION_KEY is invalid."
            ) from error


class GmailOAuthService:
    def __init__(
        self,
        *,
        db: Session,
        settings: Settings | None = None,
        email_service: EmailService | None = None,
        oauth_client: GmailOAuthHTTPClient | None = None,
        token_vault: LocalEncryptedGmailTokenVault | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.email_service = email_service or EmailService(db=db)
        self.oauth_client = oauth_client or GmailOAuthHTTPClient(
            settings=self.settings
        )
        self.token_vault = token_vault or LocalEncryptedGmailTokenVault(
            settings=self.settings
        )

    def build_authorization_url(
        self,
        *,
        user_id: int | None = None,
        login_hint: str | None = None,
    ) -> GmailOAuthStateResult:
        self._require_config()

        resolved_user_id = user_id or self.settings.default_user_id
        state = self._dump_state(
            {
                "user_id": resolved_user_id,
                "nonce": secrets.token_urlsafe(24),
                "issued_at": datetime.now(UTC).timestamp(),
            }
        )

        query = {
            "client_id": self.settings.gmail_oauth_client_id,
            "redirect_uri": self.settings.gmail_oauth_redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.settings.gmail_oauth_scopes),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }

        if login_hint:
            query["login_hint"] = login_hint.strip()

        authorization_url = (
            f"{self.settings.gmail_oauth_authorize_url}?{urlencode(query)}"
        )

        return GmailOAuthStateResult(
            authorization_url=authorization_url,
            state=state,
            expires_in_seconds=GMAIL_OAUTH_STATE_MAX_AGE_SECONDS,
        )

    def handle_callback(
        self,
        *,
        code: str,
        state: str,
    ) -> GmailOAuthCallbackResult:
        payload = self._load_state(state)
        user_id = int(payload["user_id"])

        token_bundle = self.oauth_client.exchange_code_for_tokens(code=code)
        user_info = self.oauth_client.fetch_user_info(
            access_token=token_bundle.access_token
        )
        account = self._create_or_update_account(
            user_id=user_id,
            user_info=user_info,
            token_bundle=token_bundle,
        )

        token_persisted = False
        if self.settings.gmail_oauth_persist_tokens:
            self.token_vault.store_tokens(
                email_account_id=account.id,
                token_bundle=token_bundle,
            )
            token_persisted = True

        logger.info(
            "Gmail OAuth callback completed",
            extra={
                "email_account_id": account.id,
                "user_id": user_id,
                "token_persisted": token_persisted,
            },
        )

        return GmailOAuthCallbackResult(
            account=account,
            token_persisted=token_persisted,
        )

    def disconnect_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
        revoke_remote: bool = True,
        delete_synced_messages: bool = False,
    ) -> GmailOAuthDisconnectResult:
        resolved_user_id = user_id or self.settings.default_user_id
        account = self.email_service.get_account(
            email_account_id=email_account_id,
            user_id=resolved_user_id,
        )

        if account is None:
            from backend.app.services.email import EmailAccountNotFoundError

            raise EmailAccountNotFoundError(
                f"Email account not found: {email_account_id}"
            )

        if account.provider != "gmail":
            raise GmailOAuthError(
                "Only Gmail accounts can be disconnected through Gmail OAuth."
            )

        token_bundle = self.token_vault.load_tokens(
            email_account_id=email_account_id
        )
        remote_revoked = False

        if revoke_remote and token_bundle is not None:
            revoke_token = token_bundle.refresh_token or token_bundle.access_token
            remote_revoked = self.oauth_client.revoke_token(
                token=revoke_token,
            )

        local_tokens_deleted = self.token_vault.delete_tokens(
            email_account_id=email_account_id
        )

        deleted_messages_count = 0
        if delete_synced_messages:
            deleted_messages_count = self.email_service.delete_messages_for_account(
                email_account_id=email_account_id,
                user_id=resolved_user_id,
            )

        provider_metadata = dict(account.provider_metadata or {})
        provider_metadata["oauth_disconnected_at"] = datetime.now(UTC).isoformat()
        provider_metadata["oauth_storage"] = (
            "deleted" if local_tokens_deleted else "not_available"
        )
        provider_metadata["remote_revoked"] = remote_revoked

        disconnected_account = (
            self.email_service.update_account_connection_metadata(
                email_account_id=email_account_id,
                provider_metadata=provider_metadata,
                status="disconnected",
                user_id=resolved_user_id,
            )
        )

        logger.info(
            "Gmail OAuth account disconnected",
            extra={
                "email_account_id": email_account_id,
                "user_id": resolved_user_id,
                "remote_revoked": remote_revoked,
                "local_tokens_deleted": local_tokens_deleted,
                "deleted_messages_count": deleted_messages_count,
            },
        )

        return GmailOAuthDisconnectResult(
            account=disconnected_account,
            remote_revoked=remote_revoked,
            local_tokens_deleted=local_tokens_deleted,
            deleted_messages_count=deleted_messages_count,
        )

    def _create_or_update_account(
        self,
        *,
        user_id: int,
        user_info: GmailOAuthUserInfo,
        token_bundle: GmailTokenBundle,
    ) -> EmailAccount:
        provider_metadata = {
            "gmail_user_id": "me",
            "google_subject_id": user_info.google_user_id,
            "gmail_scopes": self._granted_scopes(token_bundle),
            "gmail_verified_email": user_info.verified_email,
            "oauth_connected_at": datetime.now(UTC).isoformat(),
            "oauth_storage": (
                "local_encrypted_file"
                if self.settings.gmail_oauth_persist_tokens
                else "not_persisted"
            ),
        }
        existing_account = self._find_existing_account(
            user_id=user_id,
            email_address=user_info.email,
        )

        if existing_account is not None:
            return self.email_service.update_account_connection_metadata(
                email_account_id=existing_account.id,
                provider_metadata=provider_metadata,
                status="active",
                user_id=user_id,
            )

        try:
            return self.email_service.create_account(
                provider="gmail",
                email_address=user_info.email,
                display_name=user_info.email,
                sync_metadata={},
                provider_metadata=provider_metadata,
                user_id=user_id,
            )
        except DuplicateEmailAccountError:
            existing_account = self._find_existing_account(
                user_id=user_id,
                email_address=user_info.email,
            )

            if existing_account is None:
                raise

            return self.email_service.update_account_connection_metadata(
                email_account_id=existing_account.id,
                provider_metadata=provider_metadata,
                status="active",
                user_id=user_id,
            )

    def _find_existing_account(
        self,
        *,
        user_id: int,
        email_address: str,
    ) -> EmailAccount | None:
        return (
            self.db.query(EmailAccount)
            .filter(
                EmailAccount.user_id == user_id,
                EmailAccount.provider == "gmail",
                EmailAccount.email_address == email_address,
            )
            .first()
        )

    def _load_state(
        self,
        state: str,
    ) -> dict[str, Any]:
        try:
            encoded_payload, encoded_signature = state.split(".", 1)
        except ValueError as error:
            raise GmailOAuthStateError("Gmail OAuth state is invalid.") from error

        expected_signature = self._sign_state_payload(encoded_payload)

        if not hmac.compare_digest(encoded_signature, expected_signature):
            raise GmailOAuthStateError("Gmail OAuth state is invalid.")

        try:
            payload = json.loads(
                base64.urlsafe_b64decode(
                    self._with_base64_padding(encoded_payload)
                ).decode("utf-8")
            )
        except Exception as error:
            raise GmailOAuthStateError(
                "Gmail OAuth state payload is invalid."
            ) from error

        if not isinstance(payload, dict) or "user_id" not in payload:
            raise GmailOAuthStateError("Gmail OAuth state payload is invalid.")

        issued_at = payload.get("issued_at")

        if not isinstance(issued_at, int | float):
            raise GmailOAuthStateError("Gmail OAuth state payload is invalid.")

        age_seconds = datetime.now(UTC).timestamp() - float(issued_at)

        if age_seconds > GMAIL_OAUTH_STATE_MAX_AGE_SECONDS:
            raise GmailOAuthStateError("Gmail OAuth state has expired.")

        return payload

    def _dump_state(
        self,
        payload: dict[str, Any],
    ) -> str:
        encoded_payload = (
            base64.urlsafe_b64encode(
                json.dumps(payload, separators=(",", ":")).encode("utf-8")
            )
            .decode("utf-8")
            .rstrip("=")
        )
        signature = self._sign_state_payload(encoded_payload)

        return f"{encoded_payload}.{signature}"

    def _sign_state_payload(
        self,
        encoded_payload: str,
    ) -> str:
        signature = hmac.new(
            self._state_secret().encode("utf-8"),
            f"{GMAIL_OAUTH_STATE_SALT}.{encoded_payload}".encode("utf-8"),
            hashlib.sha256,
        ).digest()

        return base64.urlsafe_b64encode(signature).decode("utf-8").rstrip("=")

    def _with_base64_padding(
        self,
        value: str,
    ) -> str:
        return value + "=" * (-len(value) % 4)

    def _granted_scopes(
        self,
        token_bundle: GmailTokenBundle,
    ) -> list[str]:
        if token_bundle.scope:
            return [
                scope.strip()
                for scope in token_bundle.scope.split()
                if scope.strip()
            ]

        return list(self.settings.gmail_oauth_scopes)

    def _require_config(self) -> None:
        if (
            not self.settings.gmail_oauth_client_id
            or not self.settings.gmail_oauth_client_secret
        ):
            raise GmailOAuthConfigError(
                "Gmail OAuth client ID and client secret must be configured."
            )

    def _state_secret(self) -> str:
        return (
            self.settings.gmail_oauth_client_secret
            or self.settings.llm_api_key
            or self.settings.app_name
        )
