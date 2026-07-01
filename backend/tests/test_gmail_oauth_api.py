from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.gmail_oauth import (
    GmailOAuthConfigError,
    GmailOAuthDisconnectResult,
    GmailOAuthStateResult,
    GmailOAuthTokenExchangeError,
)


class FakeEmailAccount:
    def __init__(self) -> None:
        now = datetime(2026, 6, 30, 7, 0, tzinfo=UTC).replace(tzinfo=None)

        self.id = 1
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


class FakeCallbackResult:
    def __init__(self) -> None:
        self.account = FakeEmailAccount()
        self.token_persisted = False


def override_get_db():
    yield None


def test_gmail_connect_returns_authorization_url(monkeypatch) -> None:
    class FakeGmailOAuthService:
        def __init__(self, db) -> None:
            pass

        def build_authorization_url(self, *, user_id=1, login_hint=None):
            assert user_id == 1
            assert login_hint == "rahul@example.com"
            return GmailOAuthStateResult(
                authorization_url="https://accounts.google.com/o/oauth2/v2/auth",
                state="signed-state",
                expires_in_seconds=600,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.GmailOAuthService",
        FakeGmailOAuthService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/accounts/gmail/connect"
            "?login_hint=rahul@example.com"
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["authorization_url"].startswith(
            "https://accounts.google.com"
        )
        assert payload["state"] == "signed-state"
        assert payload["expires_in_seconds"] == 600
    finally:
        app.dependency_overrides.clear()


def test_gmail_connect_returns_503_when_not_configured(monkeypatch) -> None:
    class FakeGmailOAuthService:
        def __init__(self, db) -> None:
            pass

        def build_authorization_url(self, *, user_id=1, login_hint=None):
            raise GmailOAuthConfigError("Gmail OAuth is not configured.")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.GmailOAuthService",
        FakeGmailOAuthService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/emails/accounts/gmail/connect")

        assert response.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_gmail_callback_returns_connected_account(monkeypatch) -> None:
    class FakeGmailOAuthService:
        def __init__(self, db) -> None:
            pass

        def handle_callback(self, *, code, state):
            assert code == "code-1"
            assert state == "state-1"
            return FakeCallbackResult()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.GmailOAuthService",
        FakeGmailOAuthService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/accounts/gmail/callback?code=code-1&state=state-1"
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["email_account_id"] == 1
        assert payload["email_address"] == "rahul@example.com"
        assert payload["provider"] == "gmail"
        assert payload["token_persisted"] is False
    finally:
        app.dependency_overrides.clear()


def test_gmail_callback_returns_502_for_token_exchange_failure(
    monkeypatch,
) -> None:
    class FakeGmailOAuthService:
        def __init__(self, db) -> None:
            pass

        def handle_callback(self, *, code, state):
            raise GmailOAuthTokenExchangeError("Token exchange failed.")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.GmailOAuthService",
        FakeGmailOAuthService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/accounts/gmail/callback?code=code-1&state=state-1"
        )

        assert response.status_code == 502
    finally:
        app.dependency_overrides.clear()


def test_gmail_disconnect_returns_disconnect_result(monkeypatch) -> None:
    class FakeGmailOAuthService:
        def __init__(self, db) -> None:
            pass

        def disconnect_account(
            self,
            *,
            email_account_id,
            user_id,
            revoke_remote,
            delete_synced_messages,
        ):
            assert email_account_id == 1
            assert user_id == 1
            assert revoke_remote is True
            assert delete_synced_messages is True

            account = FakeEmailAccount()
            account.status = "disconnected"

            return GmailOAuthDisconnectResult(
                account=account,
                remote_revoked=True,
                local_tokens_deleted=True,
                deleted_messages_count=3,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.GmailOAuthService",
        FakeGmailOAuthService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/emails/accounts/1/gmail/disconnect",
            json={
                "revoke_remote": True,
                "delete_synced_messages": True,
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["email_account_id"] == 1
        assert payload["email_address"] == "rahul@example.com"
        assert payload["account_status"] == "disconnected"
        assert payload["remote_revoked"] is True
        assert payload["local_tokens_deleted"] is True
        assert payload["deleted_messages_count"] == 3
    finally:
        app.dependency_overrides.clear()
