from datetime import UTC, datetime

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.email_provider_registry import (
    EmailProviderUnavailableError,
)
from backend.app.services.email_sync import (
    EmailProviderFetchRequest,
    EmailProviderFetchResult,
    EmailProviderRetryableError,
    EmailSyncMessagePayload,
)


class FakeEmailAccount:
    def __init__(
        self,
        *,
        account_id: int = 1,
        provider: str = "gmail",
        status: str = "active",
    ) -> None:
        now = datetime(2026, 6, 28, 7, 0, tzinfo=UTC).replace(tzinfo=None)

        self.id = account_id
        self.user_id = 1
        self.provider = provider
        self.email_address = "rahul@example.com"
        self.display_name = "Rahul"
        self.status = status
        self.last_synced_at = None
        self.created_at = now
        self.updated_at = now
        self.archived_at = now if status == "archived" else None
        self.sync_metadata = {}
        self.provider_metadata = {}


class FakeProviderClient:
    def __init__(self) -> None:
        self.requests: list[EmailProviderFetchRequest] = []

    def fetch_messages(
        self,
        request: EmailProviderFetchRequest,
    ) -> EmailProviderFetchResult:
        self.requests.append(request)

        return EmailProviderFetchResult(
            messages=[
                EmailSyncMessagePayload(
                    external_message_id="msg-1",
                    subject="Interview confirmation",
                    sender_email="careers@example.com",
                    received_at=datetime(2026, 6, 28, 7, 0, tzinfo=UTC),
                    category="important",
                    importance_score=9,
                    importance_reason="Needs a reply today.",
                    is_action_required=True,
                    summary="The sender asks for confirmation.",
                    provider_labels=["INBOX", "IMPORTANT"],
                )
            ],
            sync_token="cursor-1",
            sync_metadata={"history_id": "200"},
            provider_metadata={"provider_page_count": 1},
        )


class FailingProviderClient:
    def fetch_messages(
        self,
        request: EmailProviderFetchRequest,
    ) -> EmailProviderFetchResult:
        raise EmailProviderRetryableError(
            "Gmail rate limited the request.",
            status_code=429,
            retry_after_seconds=0,
        )


def override_get_db():
    yield None


def test_sync_email_account_returns_sync_summary(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            self.account = FakeEmailAccount()

        def get_account(self, *, email_account_id, user_id=1):
            assert email_account_id == 1
            assert user_id == 1
            return self.account

        def bulk_upsert_messages(
            self,
            *,
            email_account_id,
            message_payloads,
            user_id=1,
        ):
            assert email_account_id == 1
            assert len(message_payloads) == 1

            class Result:
                inserted_count = 1
                updated_count = 0
                failures = []

                @property
                def failed_count(self):
                    return 0

            return Result()

        def update_account_sync_state(
            self,
            *,
            email_account_id,
            sync_metadata=None,
            provider_metadata=None,
            last_synced_at=None,
            user_id=1,
        ):
            assert email_account_id == 1
            assert sync_metadata == {
                "history_id": "200",
                "sync_cursor": "cursor-1",
            }
            assert provider_metadata == {"provider_page_count": 1}
            assert last_synced_at is not None
            return self.account

    class FakeRegistry:
        def get_client(self, *, account):
            assert account.provider == "gmail"
            return FakeProviderClient()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailProviderRegistry",
        FakeRegistry,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/emails/accounts/1/sync",
            json={
                "page_size": 50,
                "max_pages": 2,
                "max_retries": 1,
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["email_account_id"] == 1
        assert payload["inserted_count"] == 1
        assert payload["updated_count"] == 0
        assert payload["skipped_count"] == 0
        assert payload["failed_count"] == 0
        assert payload["page_count"] == 1
        assert payload["retry_count"] == 0
        assert payload["completed_successfully"] is True
    finally:
        app.dependency_overrides.clear()


def test_sync_email_account_returns_404_for_missing_account(
    monkeypatch,
) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def get_account(self, *, email_account_id, user_id=1):
            return None

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post("/emails/accounts/999/sync", json={})

        assert response.status_code == 404
        assert response.json()["detail"] == "Email account not found: 999"
    finally:
        app.dependency_overrides.clear()


def test_sync_email_account_returns_409_for_paused_account(
    monkeypatch,
) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            self.account = FakeEmailAccount(status="paused")

        def get_account(self, *, email_account_id, user_id=1):
            return self.account

        def bulk_upsert_messages(self, **kwargs):
            raise AssertionError("Paused account should not sync")

    class FakeRegistry:
        def get_client(self, *, account):
            return FakeProviderClient()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailProviderRegistry",
        FakeRegistry,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post("/emails/accounts/1/sync", json={})

        assert response.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_sync_email_account_returns_503_when_provider_is_not_connected(
    monkeypatch,
) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            self.account = FakeEmailAccount(provider="gmail")

        def get_account(self, *, email_account_id, user_id=1):
            return self.account

    class FakeRegistry:
        def get_client(self, *, account):
            raise EmailProviderUnavailableError(
                "gmail sync provider is not connected yet."
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailProviderRegistry",
        FakeRegistry,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post("/emails/accounts/1/sync", json={})

        assert response.status_code == 503
        assert response.json()["detail"] == (
            "gmail sync provider is not connected yet."
        )
    finally:
        app.dependency_overrides.clear()


def test_sync_email_account_returns_502_for_provider_failure(
    monkeypatch,
) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            self.account = FakeEmailAccount()

        def get_account(self, *, email_account_id, user_id=1):
            return self.account

    class FakeRegistry:
        def get_client(self, *, account):
            return FailingProviderClient()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailProviderRegistry",
        FakeRegistry,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/emails/accounts/1/sync",
            json={"max_retries": 0},
        )

        assert response.status_code == 502
    finally:
        app.dependency_overrides.clear()


def test_sync_email_account_rejects_invalid_request() -> None:
    client = TestClient(app)

    response = client.post(
        "/emails/accounts/1/sync",
        json={
            "page_size": 0,
        },
    )

    assert response.status_code == 422