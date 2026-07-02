from datetime import UTC, datetime

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.email import (
    DuplicateEmailAccountError,
    DuplicateEmailMessageError,
    EmailAccountNotFoundError,
    EmailMessageNotFoundError,
    InvalidEmailAccountStatusError,
    InvalidEmailMessageCategoryError,
    InvalidEmailMessageDataError,
    InvalidEmailMessageStatusError,
    InvalidEmailStateTransitionError,
)


def now_utc() -> datetime:
    return datetime(2026, 6, 25, 9, 0, tzinfo=UTC)


class FakeEmailAccount:
    def __init__(
        self,
        account_id: int = 1,
        provider: str = "gmail",
        email_address: str = "rahul@example.com",
        status: str = "active",
    ) -> None:
        now = now_utc()

        self.id = account_id
        self.user_id = 1
        self.provider = provider
        self.email_address = email_address
        self.display_name = "Rahul"
        self.status = status
        self.last_synced_at = None
        self.created_at = now
        self.updated_at = now
        self.archived_at = now if status == "archived" else None
        self.sync_metadata = {}
        self.provider_metadata = {}


class FakeEmailMessage:
    def __init__(
        self,
        message_id: int = 1,
        subject: str = "Interview update",
        category: str = "important",
        status: str = "unread",
    ) -> None:
        now = now_utc()

        self.id = message_id
        self.user_id = 1
        self.email_account_id = 1
        self.external_message_id = f"gmail-{message_id}"
        self.thread_id = "thread-1"
        self.subject = subject
        self.sender_name = "Recruiter"
        self.sender_email = "recruiter@example.com"
        self.received_at = now
        self.category = category
        self.category_confidence = 0.9
        self.status = status
        self.importance_score = 9
        self.importance_reason = "Needs a reply today."
        self.is_action_required = True
        self.action_due_at = now
        self.summary = "Recruiter asked for interview confirmation."
        self.snippet = "Please confirm your availability."
        self.email_url = "https://mail.google.com/mail/u/0/#inbox/gmail-1"
        self.has_attachments = False
        self.attachment_count = 0
        self.provider_labels = ["INBOX", "IMPORTANT"]
        self.email_metadata = {}
        self.archived_at = now if status == "archived" else None
        self.created_at = now
        self.updated_at = now


def override_get_db():
    yield None


def message_payload() -> dict:
    return {
        "email_account_id": 1,
        "external_message_id": "gmail-1",
        "thread_id": "thread-1",
        "subject": "Interview update",
        "sender_name": "Recruiter",
        "sender_email": "recruiter@example.com",
        "received_at": now_utc().isoformat(),
        "category": "important",
        "category_confidence": 0.9,
        "status": "unread",
        "importance_score": 9,
        "importance_reason": "Needs a reply today.",
        "is_action_required": True,
        "action_due_at": now_utc().isoformat(),
        "summary": "Recruiter asked for interview confirmation.",
        "snippet": "Please confirm your availability.",
        "email_url": "https://mail.google.com/mail/u/0/#inbox/gmail-1",
        "has_attachments": False,
        "attachment_count": 0,
        "provider_labels": ["INBOX", "IMPORTANT"],
        "email_metadata": {"source": "gmail_sync"},
    }


def test_list_email_accounts_passes_filters(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_accounts(
            self,
            *,
            provider=None,
            status=None,
            include_archived=False,
            limit=50,
            user_id=1,
        ):
            assert provider == "gmail"
            assert status == "active"
            assert include_archived is True
            assert limit == 25
            assert user_id == 1
            return [FakeEmailAccount()]

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/accounts"
            "?provider=gmail"
            "&status=active"
            "&include_archived=true"
            "&limit=25"
        )

        assert response.status_code == 200
        assert response.json()[0]["email_address"] == "rahul@example.com"
    finally:
        app.dependency_overrides.clear()


def test_list_email_accounts_hides_internal_sync_tokens(monkeypatch) -> None:
    class AccountWithInternalSyncState(FakeEmailAccount):
        def __init__(self) -> None:
            super().__init__()
            self.sync_metadata = {
                "next_page_token": "secret-cursor",
                "gmail_result_size_estimate": 10,
            }
            self.provider_metadata = {
                "gmail_user_id": "me",
                "access_token": "secret-token",
            }

    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_accounts(
            self,
            *,
            provider=None,
            status=None,
            include_archived=False,
            limit=50,
            user_id=1,
        ):
            return [AccountWithInternalSyncState()]

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/emails/accounts")

        assert response.status_code == 200
        account = response.json()[0]
        assert account["sync_metadata"] == {
            "gmail_result_size_estimate": 10
        }
        assert account["provider_metadata"] == {
            "gmail_user_id": "me"
        }
    finally:
        app.dependency_overrides.clear()


def test_create_email_account_returns_created_account(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def create_account(self, **kwargs):
            assert kwargs["provider"] == "gmail"
            assert kwargs["email_address"] == "rahul@example.com"
            assert kwargs["display_name"] == "Rahul"
            assert kwargs["user_id"] == 1
            return FakeEmailAccount()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/emails/accounts",
            json={
                "provider": "gmail",
                "email_address": "rahul@example.com",
                "display_name": "Rahul",
            },
        )

        assert response.status_code == 201
        assert response.json()["provider"] == "gmail"
    finally:
        app.dependency_overrides.clear()


def test_create_email_account_returns_409_for_duplicate(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def create_account(self, **kwargs):
            raise DuplicateEmailAccountError("Email account already exists.")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/emails/accounts",
            json={
                "provider": "gmail",
                "email_address": "rahul@example.com",
            },
        )

        assert response.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_update_email_account_resume(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def resume_account(self, *, email_account_id, user_id=1):
            assert email_account_id == 1
            assert user_id == 1
            return FakeEmailAccount(status="active")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/emails/accounts/1",
            json={"action": "resume"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "active"
    finally:
        app.dependency_overrides.clear()


def test_email_stats_endpoint_returns_dashboard_counts(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def get_email_stats(
            self,
            *,
            email_account_id=None,
            today_start=None,
            today_end=None,
            high_priority_min_score=7,
            user_id=1,
        ):
            assert email_account_id == 1
            assert today_start == now_utc()
            assert today_end == now_utc()
            assert high_priority_min_score == 8
            assert user_id == 1

            return {
                "user_id": 1,
                "email_account_id": 1,
                "total_count": 4,
                "unread_count": 2,
                "action_required_count": 1,
                "high_priority_count": 2,
                "today_count": 3,
                "archived_count": 1,
                "by_category": [
                    {"category": "important", "count": 2},
                    {"category": "work", "count": 1},
                ],
            }

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/stats"
            "?email_account_id=1"
            "&today_start=2026-06-25T09:00:00Z"
            "&today_end=2026-06-25T09:00:00Z"
            "&high_priority_min_score=8"
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 4
        assert payload["unread_count"] == 2
        assert payload["action_required_count"] == 1
        assert payload["by_category"][0] == {
            "category": "important",
            "count": 2,
        }
    finally:
        app.dependency_overrides.clear()


def test_list_email_messages_passes_filters(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_messages(self, **kwargs):
            assert kwargs["email_account_id"] == 1
            assert kwargs["category"] == "important"
            assert kwargs["status"] == "unread"
            assert kwargs["min_importance_score"] == 7
            assert kwargs["sender_email"] == "recruiter@example.com"
            assert kwargs["include_archived"] is False
            assert kwargs["limit"] == 10
            assert kwargs["user_id"] == 1
            return [FakeEmailMessage()]

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/messages"
            "?email_account_id=1"
            "&category=important"
            "&status=unread"
            "&min_importance_score=7"
            "&sender_email=recruiter@example.com"
            "&limit=10"
        )

        assert response.status_code == 200
        assert response.json()[0]["subject"] == "Interview update"
    finally:
        app.dependency_overrides.clear()


def test_create_email_message_passes_provider_labels(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def create_message(self, **kwargs):
            assert kwargs["provider_labels"] == ["INBOX", "IMPORTANT"]
            assert kwargs["email_metadata"] == {"source": "gmail_sync"}
            assert kwargs["user_id"] == 1
            return FakeEmailMessage()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/emails/messages",
            json=message_payload(),
        )

        assert response.status_code == 201
        assert response.json()["provider_labels"] == ["INBOX", "IMPORTANT"]
    finally:
        app.dependency_overrides.clear()


def test_upsert_email_message_passes_provider_labels(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def upsert_message(self, **kwargs):
            assert kwargs["provider_labels"] == ["INBOX", "IMPORTANT"]
            assert kwargs["external_message_id"] == "gmail-1"
            assert kwargs["user_id"] == 1
            return FakeEmailMessage()

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.put(
            "/emails/messages",
            json=message_payload(),
        )

        assert response.status_code == 200
        assert response.json()["external_message_id"] == "gmail-1"
    finally:
        app.dependency_overrides.clear()


def test_search_email_messages_passes_query(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def search_messages(self, **kwargs):
            assert kwargs["query_text"] == "interview"
            assert kwargs["categories"] == ["important", "work"]
            assert kwargs["limit"] == 5
            assert kwargs["user_id"] == 1
            return [FakeEmailMessage()]

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/messages/search"
            "?query=interview"
            "&categories=important"
            "&categories=work"
            "&limit=5"
        )

        assert response.status_code == 200
        assert response.json()[0]["category"] == "important"
    finally:
        app.dependency_overrides.clear()


def test_daily_briefing_email_messages_endpoint(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_daily_briefing_messages(self, **kwargs):
            assert kwargs["limit"] == 10
            assert kwargs["user_id"] == 1
            return [FakeEmailMessage()]

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/emails/messages/daily-briefing")

        assert response.status_code == 200
        assert response.json()[0]["is_action_required"] is True
    finally:
        app.dependency_overrides.clear()


def test_list_email_thread_messages_endpoint(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_thread_messages(self, **kwargs):
            assert kwargs["thread_id"] == "thread-1"
            assert kwargs["email_account_id"] == 1
            assert kwargs["user_id"] == 1
            return [FakeEmailMessage()]

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/emails/messages/thread/thread-1?email_account_id=1"
        )

        assert response.status_code == 200
        assert response.json()[0]["thread_id"] == "thread-1"
    finally:
        app.dependency_overrides.clear()


def test_update_email_message_mark_important_passes_reason(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def mark_message_important(
            self,
            *,
            email_message_id,
            importance_reason=None,
            user_id=1,
        ):
            assert email_message_id == 1
            assert importance_reason == "Reply before evening."
            assert user_id == 1
            message = FakeEmailMessage(category="important")
            message.importance_reason = importance_reason
            return message

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/emails/messages/1",
            json={
                "action": "mark_important",
                "importance_reason": "Reply before evening.",
            },
        )

        assert response.status_code == 200
        assert response.json()["importance_reason"] == "Reply before evening."
    finally:
        app.dependency_overrides.clear()


def test_create_email_message_returns_404_for_missing_account(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def create_message(self, **kwargs):
            raise EmailAccountNotFoundError("Email account not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        payload = message_payload()
        payload["email_account_id"] = 999

        client = TestClient(app)
        response = client.post("/emails/messages", json=payload)

        assert response.status_code == 404
        assert response.json()["detail"] == "Email account not found: 999"
    finally:
        app.dependency_overrides.clear()


def test_create_email_message_returns_409_for_duplicate(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def create_message(self, **kwargs):
            raise DuplicateEmailMessageError("Email message already exists.")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post("/emails/messages", json=message_payload())

        assert response.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_list_email_messages_returns_400_for_invalid_category(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_messages(self, **kwargs):
            raise InvalidEmailMessageCategoryError(
                "Invalid email category: urgent"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/emails/messages?category=urgent")

        assert response.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_list_email_messages_returns_400_for_invalid_status(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_messages(self, **kwargs):
            raise InvalidEmailMessageStatusError(
                "Invalid email status: deleted"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/emails/messages?status=deleted")

        assert response.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_update_email_message_returns_404_for_missing_message(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def mark_message_read(self, **kwargs):
            raise EmailMessageNotFoundError("Email message not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/emails/messages/999",
            json={"action": "mark_read"},
        )

        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_update_email_message_returns_409_for_invalid_transition(
    monkeypatch,
) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def restore_message(self, **kwargs):
            raise InvalidEmailStateTransitionError(
                "Only archived email messages can be restored."
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/emails/messages/1",
            json={"action": "restore"},
        )

        assert response.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_account_list_returns_400_for_invalid_status(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def list_accounts(self, **kwargs):
            raise InvalidEmailAccountStatusError(
                "Invalid email account status: deleted"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/emails/accounts?status=deleted")

        assert response.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_update_account_returns_404_for_missing_account(monkeypatch) -> None:
    class FakeEmailService:
        def __init__(self, db) -> None:
            pass

        def pause_account(self, **kwargs):
            raise EmailAccountNotFoundError("Email account not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.emails.EmailService",
        FakeEmailService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/emails/accounts/999",
            json={"action": "pause"},
        )

        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_create_email_message_rejects_invalid_payload() -> None:
    client = TestClient(app)

    response = client.post(
        "/emails/messages",
        json={
            "email_account_id": 1,
            "external_message_id": "gmail-1",
            "subject": "Interview update",
            "sender_email": "not-an-email",
            "received_at": now_utc().isoformat(),
        },
    )

    assert response.status_code == 422
