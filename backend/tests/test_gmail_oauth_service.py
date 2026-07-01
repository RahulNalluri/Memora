from __future__ import annotations

from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet

from backend.app.core.config import Settings
from backend.app.services.gmail_oauth import (
    GmailOAuthConfigError,
    GmailOAuthService,
    GmailOAuthStateError,
    GmailOAuthUserInfo,
    GmailTokenBundle,
    LocalEncryptedGmailTokenVault,
)


class FakeEmailAccount:
    def __init__(self) -> None:
        now = datetime(2026, 6, 30, 7, 0, tzinfo=UTC).replace(tzinfo=None)

        self.id = 10
        self.user_id = 1
        self.provider = "gmail"
        self.email_address = "rahul@example.com"
        self.display_name = "rahul@example.com"
        self.status = "active"
        self.last_synced_at = None
        self.created_at = now
        self.updated_at = now
        self.archived_at = None
        self.sync_metadata = {}
        self.provider_metadata = {}


class FakeEmailService:
    def __init__(self) -> None:
        self.created_kwargs = None
        self.updated_kwargs = None
        self.deleted_messages_kwargs = None
        self.disconnected_messages_deleted = 0
        self.account = FakeEmailAccount()

    def create_account(self, **kwargs):
        self.created_kwargs = kwargs
        return self.account

    def update_account_connection_metadata(self, **kwargs):
        self.updated_kwargs = kwargs
        self.account.status = kwargs.get("status", self.account.status)
        self.account.provider_metadata = kwargs["provider_metadata"]
        return self.account

    def get_account(self, **kwargs):
        return self.account

    def delete_messages_for_account(self, **kwargs):
        self.deleted_messages_kwargs = kwargs
        return self.disconnected_messages_deleted


class FakeQuery:
    def __init__(self, account=None) -> None:
        self.account = account

    def filter(self, *args):
        return self

    def first(self):
        return self.account


class FakeDB:
    def __init__(self, account=None) -> None:
        self.account = account

    def query(self, model):
        return FakeQuery(self.account)


class FakeOAuthClient:
    def __init__(self) -> None:
        self.revoked_token = None

    def exchange_code_for_tokens(self, *, code):
        assert code == "callback-code"
        return GmailTokenBundle(
            access_token="access-token",
            refresh_token="refresh-token",
            expires_in=3600,
            scope=(
                "https://www.googleapis.com/auth/gmail.readonly "
                "https://www.googleapis.com/auth/userinfo.email"
            ),
            token_type="Bearer",
        )

    def fetch_user_info(self, *, access_token):
        assert access_token == "access-token"
        return GmailOAuthUserInfo(
            email="rahul@example.com",
            verified_email=True,
            google_user_id="google-user-1",
        )

    def revoke_token(self, *, token):
        self.revoked_token = token
        return True


class FakeTokenVault:
    def __init__(self) -> None:
        self.stored_account_id = None
        self.deleted_account_id = None
        self.token_bundle = None

    def store_tokens(self, *, email_account_id, token_bundle):
        self.stored_account_id = email_account_id

    def load_tokens(self, *, email_account_id):
        return self.token_bundle

    def delete_tokens(self, *, email_account_id):
        self.deleted_account_id = email_account_id
        return self.token_bundle is not None


def make_settings(**overrides) -> Settings:
    values = {
        "gmail_oauth_client_id": "client-id",
        "gmail_oauth_client_secret": "client-secret",
        "gmail_oauth_redirect_uri": (
            "http://127.0.0.1:8000/emails/accounts/gmail/callback"
        ),
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def test_build_authorization_url_includes_required_google_parameters() -> None:
    service = GmailOAuthService(
        db=FakeDB(),
        settings=make_settings(),
        email_service=FakeEmailService(),
        oauth_client=FakeOAuthClient(),
        token_vault=FakeTokenVault(),
    )

    result = service.build_authorization_url(
        user_id=1,
        login_hint="rahul@example.com",
    )

    assert result.state
    assert result.expires_in_seconds == 600
    assert "https://accounts.google.com/o/oauth2/v2/auth" in (
        result.authorization_url
    )
    assert "client_id=client-id" in result.authorization_url
    assert "response_type=code" in result.authorization_url
    assert "access_type=offline" in result.authorization_url
    assert "prompt=consent" in result.authorization_url
    assert "login_hint=rahul%40example.com" in result.authorization_url


def test_build_authorization_url_rejects_missing_config() -> None:
    service = GmailOAuthService(
        db=FakeDB(),
        settings=make_settings(
            gmail_oauth_client_id=None,
            gmail_oauth_client_secret=None,
        ),
        email_service=FakeEmailService(),
        oauth_client=FakeOAuthClient(),
        token_vault=FakeTokenVault(),
    )

    with pytest.raises(
        GmailOAuthConfigError,
        match="client ID and client secret",
    ):
        service.build_authorization_url(user_id=1)


def test_callback_creates_gmail_account_without_storing_plain_tokens() -> None:
    email_service = FakeEmailService()
    token_vault = FakeTokenVault()
    service = GmailOAuthService(
        db=FakeDB(),
        settings=make_settings(),
        email_service=email_service,
        oauth_client=FakeOAuthClient(),
        token_vault=token_vault,
    )
    state_result = service.build_authorization_url(user_id=1)

    result = service.handle_callback(
        code="callback-code",
        state=state_result.state,
    )

    assert result.account.id == 10
    assert result.token_persisted is False
    assert token_vault.stored_account_id is None
    assert email_service.created_kwargs["provider"] == "gmail"
    provider_metadata = email_service.created_kwargs["provider_metadata"]
    assert provider_metadata["gmail_user_id"] == "me"
    assert provider_metadata["google_subject_id"] == "google-user-1"
    assert provider_metadata["gmail_verified_email"] is True
    assert provider_metadata["oauth_storage"] == "not_persisted"
    assert "access_token" not in provider_metadata
    assert "refresh_token" not in provider_metadata


def test_callback_updates_existing_gmail_account() -> None:
    existing_account = FakeEmailAccount()
    email_service = FakeEmailService()
    service = GmailOAuthService(
        db=FakeDB(account=existing_account),
        settings=make_settings(),
        email_service=email_service,
        oauth_client=FakeOAuthClient(),
        token_vault=FakeTokenVault(),
    )
    state_result = service.build_authorization_url(user_id=1)

    result = service.handle_callback(
        code="callback-code",
        state=state_result.state,
    )

    assert result.account.id == 10
    assert email_service.created_kwargs is None
    assert email_service.updated_kwargs["email_account_id"] == 10
    assert email_service.updated_kwargs["status"] == "active"


def test_callback_rejects_invalid_state() -> None:
    service = GmailOAuthService(
        db=FakeDB(),
        settings=make_settings(),
        email_service=FakeEmailService(),
        oauth_client=FakeOAuthClient(),
        token_vault=FakeTokenVault(),
    )

    with pytest.raises(GmailOAuthStateError, match="invalid"):
        service.handle_callback(
            code="callback-code",
            state="invalid-state",
        )


def test_local_token_vault_requires_key_when_enabled(tmp_path) -> None:
    vault = LocalEncryptedGmailTokenVault(
        settings=make_settings(
            gmail_oauth_persist_tokens=True,
            gmail_oauth_token_dir=str(tmp_path),
            gmail_oauth_token_encryption_key=None,
        )
    )

    with pytest.raises(Exception, match="ENCRYPTION_KEY"):
        vault.store_tokens(
            email_account_id=1,
            token_bundle=GmailTokenBundle(
                access_token="access",
                refresh_token="refresh",
                expires_in=3600,
                scope="scope",
                token_type="Bearer",
            ),
        )


def test_local_token_vault_encrypts_and_loads_tokens(tmp_path) -> None:
    vault = LocalEncryptedGmailTokenVault(
        settings=make_settings(
            gmail_oauth_persist_tokens=True,
            gmail_oauth_token_dir=str(tmp_path),
            gmail_oauth_token_encryption_key=Fernet.generate_key().decode(),
        )
    )

    vault.store_tokens(
        email_account_id=1,
        token_bundle=GmailTokenBundle(
            access_token="access",
            refresh_token="refresh",
            expires_in=3600,
            scope="scope",
            token_type="Bearer",
        ),
    )

    token_file = tmp_path / "gmail_account_1.token"
    assert token_file.exists()
    assert b"access" not in token_file.read_bytes()

    token_bundle = vault.load_tokens(email_account_id=1)

    assert token_bundle.access_token == "access"
    assert token_bundle.refresh_token == "refresh"


def test_local_token_vault_deletes_tokens(tmp_path) -> None:
    vault = LocalEncryptedGmailTokenVault(
        settings=make_settings(
            gmail_oauth_persist_tokens=True,
            gmail_oauth_token_dir=str(tmp_path),
            gmail_oauth_token_encryption_key=Fernet.generate_key().decode(),
        )
    )
    vault.store_tokens(
        email_account_id=1,
        token_bundle=GmailTokenBundle(
            access_token="access",
            refresh_token="refresh",
            expires_in=3600,
            scope="scope",
            token_type="Bearer",
        ),
    )

    assert vault.delete_tokens(email_account_id=1) is True
    assert vault.load_tokens(email_account_id=1) is None


def test_disconnect_revokes_token_deletes_local_token_and_messages() -> None:
    email_service = FakeEmailService()
    email_service.disconnected_messages_deleted = 2
    oauth_client = FakeOAuthClient()
    token_vault = FakeTokenVault()
    token_vault.token_bundle = GmailTokenBundle(
        access_token="access-token",
        refresh_token="refresh-token",
        expires_in=3600,
        scope="scope",
        token_type="Bearer",
    )
    service = GmailOAuthService(
        db=FakeDB(),
        settings=make_settings(gmail_oauth_persist_tokens=True),
        email_service=email_service,
        oauth_client=oauth_client,
        token_vault=token_vault,
    )

    result = service.disconnect_account(
        email_account_id=10,
        user_id=1,
        revoke_remote=True,
        delete_synced_messages=True,
    )

    assert result.account.status == "disconnected"
    assert result.remote_revoked is True
    assert result.local_tokens_deleted is True
    assert result.deleted_messages_count == 2
    assert oauth_client.revoked_token == "refresh-token"
    assert token_vault.deleted_account_id == 10
    assert email_service.deleted_messages_kwargs["email_account_id"] == 10
    assert email_service.updated_kwargs["status"] == "disconnected"
    assert (
        email_service.updated_kwargs["provider_metadata"]["oauth_storage"]
        == "deleted"
    )
