from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.services.email import EmailService
from backend.app.services.email_sync import (
    EmailIncrementalSyncCursorExpiredError,
    EmailProviderFetchRequest,
    EmailProviderFetchResult,
    EmailProviderRetryableError,
    EmailSyncAccountNotReadyError,
    EmailSyncCancelledError,
    EmailSyncMessagePayload,
    EmailSyncService,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    testing_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = testing_session()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def aware_datetime(
    day: int = 27,
    hour: int = 9,
) -> datetime:
    return datetime(2026, 6, day, hour, 30, tzinfo=UTC)


def create_account(
    service: EmailService,
    *,
    email_address: str = "rahul@example.com",
):
    return service.create_account(
        provider="gmail",
        email_address=email_address,
        display_name="Rahul",
        sync_metadata={"sync_cursor": "cursor-old"},
        provider_metadata={"provider_account": "primary"},
        user_id=1,
    )


def message_payload(
    external_message_id: str,
    *,
    subject: str = "Internship confirmation needed",
    category: str = "important",
    importance_score: int = 9,
) -> EmailSyncMessagePayload:
    return EmailSyncMessagePayload(
        external_message_id=external_message_id,
        thread_id="thread-1",
        subject=subject,
        sender_name="Careers Team",
        sender_email="careers@example.com",
        received_at=aware_datetime(),
        category=category,
        category_confidence=0.95,
        status="unread",
        importance_score=importance_score,
        importance_reason="Sender asks for confirmation today.",
        is_action_required=True,
        action_due_at=aware_datetime(),
        summary="Reply is needed for internship confirmation.",
        snippet="Please confirm your availability.",
        email_url=f"https://mail.google.com/mail/u/0/#inbox/{external_message_id}",
        has_attachments=True,
        attachment_count=1,
        provider_labels=["INBOX", "IMPORTANT"],
        email_metadata={"safe_source": "sync-test"},
    )


class FakeProvider:
    def __init__(
        self,
        pages: list[EmailProviderFetchResult],
    ) -> None:
        self.pages = pages
        self.requests: list[EmailProviderFetchRequest] = []

    def fetch_messages(
        self,
        request: EmailProviderFetchRequest,
    ) -> EmailProviderFetchResult:
        self.requests.append(request)
        return self.pages.pop(0)


def test_sync_account_inserts_messages_and_updates_sync_state(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[message_payload("msg-1")],
                sync_token="cursor-new",
                sync_metadata={"history_id": "200"},
                provider_metadata={"last_result_size": 1},
            )
        ]
    )
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    result = sync_service.sync_account(
        email_account_id=account.id,
        provider_client=provider,
        user_id=1,
    )
    updated_account = email_service.get_account(
        email_account_id=account.id,
        user_id=1,
    )

    assert result.inserted_count == 1
    assert result.updated_count == 0
    assert result.total_messages == 1
    assert result.page_count == 1
    assert result.sync_token == "cursor-new"
    assert updated_account is not None
    assert updated_account.last_synced_at is not None
    assert updated_account.sync_metadata == {
        "sync_cursor": "cursor-new",
        "history_id": "200",
    }
    assert updated_account.provider_metadata == {
        "provider_account": "primary",
        "last_result_size": 1,
    }


def test_sync_account_updates_existing_messages(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    email_service.create_message(
        email_account_id=account.id,
        external_message_id="msg-1",
        subject="Original subject",
        sender_email="careers@example.com",
        received_at=aware_datetime(),
        user_id=1,
    )
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[
                    message_payload(
                        "msg-1",
                        subject="Updated subject",
                    )
                ],
                sync_token="cursor-new",
            )
        ]
    )
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    result = sync_service.sync_account(
        email_account_id=account.id,
        provider_client=provider,
        user_id=1,
    )
    message = email_service.get_message_by_external_id(
        email_account_id=account.id,
        external_message_id="msg-1",
        user_id=1,
    )

    assert result.inserted_count == 0
    assert result.updated_count == 1
    assert message is not None
    assert message.subject == "Updated subject"


def test_sync_account_processes_paginated_provider_results(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[message_payload("msg-1")],
                next_page_token="page-2",
                sync_token="cursor-page-1",
            ),
            EmailProviderFetchResult(
                messages=[message_payload("msg-2")],
                sync_token="cursor-page-2",
            ),
        ]
    )
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    result = sync_service.sync_account(
        email_account_id=account.id,
        provider_client=provider,
        page_size=1,
        user_id=1,
    )

    assert result.inserted_count == 2
    assert result.page_count == 2
    assert result.next_page_token is None
    assert result.sync_token == "cursor-page-2"
    assert provider.requests[0].page_token is None
    assert provider.requests[1].page_token == "page-2"


def test_sync_account_respects_max_pages(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[message_payload("msg-1")],
                next_page_token="page-2",
                sync_token="cursor-page-1",
            ),
        ]
    )
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    result = sync_service.sync_account(
        email_account_id=account.id,
        provider_client=provider,
        max_pages=1,
        user_id=1,
    )

    assert result.inserted_count == 1
    assert result.page_count == 1
    assert result.next_page_token == "page-2"
    assert result.sync_metadata["next_page_token"] == "page-2"


def test_sync_account_archives_provider_deleted_messages(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    message = email_service.create_message(
        email_account_id=account.id,
        external_message_id="deleted-msg",
        subject="Deleted upstream",
        sender_email="sender@example.com",
        received_at=aware_datetime(),
        user_id=1,
    )
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[],
                sync_token="cursor-new",
                deleted_external_message_ids=["deleted-msg", "missing-msg"],
            )
        ]
    )

    result = EmailSyncService(
        db=db_session,
        email_service=email_service,
    ).sync_account(
        email_account_id=account.id,
        provider_client=provider,
        user_id=1,
    )

    db_session.refresh(message)
    assert result.deleted_count == 1
    assert message.status == "archived"
    assert message.archived_at is not None


def test_sync_account_falls_back_when_incremental_cursor_expires(
    db_session: Session,
) -> None:
    class ExpiredThenFullProvider:
        def __init__(self) -> None:
            self.requests = []

        def fetch_messages(self, request: EmailProviderFetchRequest):
            self.requests.append(request)
            if len(self.requests) == 1:
                raise EmailIncrementalSyncCursorExpiredError("expired")
            return EmailProviderFetchResult(
                messages=[message_payload("msg-full")],
                sync_token="cursor-fresh",
            )

    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = ExpiredThenFullProvider()

    result = EmailSyncService(
        db=db_session,
        email_service=email_service,
    ).sync_account(
        email_account_id=account.id,
        provider_client=provider,
        user_id=1,
    )

    assert provider.requests[0].sync_token == "cursor-old"
    assert provider.requests[1].sync_token is None
    assert result.inserted_count == 1
    assert result.sync_token == "cursor-fresh"


def test_force_full_sync_ignores_saved_cursor(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[message_payload("msg-full")],
                sync_token="cursor-replaced",
            )
        ]
    )

    result = EmailSyncService(
        db=db_session,
        email_service=email_service,
    ).sync_account(
        email_account_id=account.id,
        provider_client=provider,
        force_full_sync=True,
        user_id=1,
    )

    assert provider.requests[0].sync_token is None
    assert provider.requests[0].page_token is None
    assert result.sync_token == "cursor-replaced"


def test_sync_account_retries_retryable_provider_error(
    db_session: Session,
) -> None:
    class FlakyProvider:
        def __init__(self) -> None:
            self.calls = 0

        def fetch_messages(
            self,
            request: EmailProviderFetchRequest,
        ) -> EmailProviderFetchResult:
            self.calls += 1

            if self.calls == 1:
                raise EmailProviderRetryableError(
                    "Rate limited",
                    status_code=429,
                    retry_after_seconds=0,
                )

            return EmailProviderFetchResult(
                messages=[message_payload("msg-1")],
                sync_token="cursor-new",
            )

    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = FlakyProvider()
    sync_service = EmailSyncService(
        db=db_session,
        email_service=email_service,
        sleep=lambda seconds: None,
    )

    result = sync_service.sync_account(
        email_account_id=account.id,
        provider_client=provider,
        user_id=1,
    )

    assert provider.calls == 2
    assert result.retry_count == 1
    assert result.inserted_count == 1


def test_sync_account_skips_invalid_message_and_continues(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    invalid_payload = message_payload("bad")
    invalid_payload.received_at = datetime(2026, 6, 27, 9, 30)
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[
                    invalid_payload,
                    message_payload("good"),
                ],
                sync_token="cursor-new",
            )
        ]
    )
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    result = sync_service.sync_account(
        email_account_id=account.id,
        provider_client=provider,
        user_id=1,
    )

    assert result.inserted_count == 1
    assert result.skipped_count == 1
    assert result.failed_count == 1
    assert result.failed_messages[0].external_message_id == "bad"


def test_sync_account_rejects_inactive_account(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    email_service.pause_account(email_account_id=account.id, user_id=1)
    provider = FakeProvider([])
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    with pytest.raises(EmailSyncAccountNotReadyError):
        sync_service.sync_account(
            email_account_id=account.id,
            provider_client=provider,
            user_id=1,
        )


def test_sync_account_can_be_cancelled(
    db_session: Session,
) -> None:
    email_service = EmailService(db=db_session)
    account = create_account(email_service)
    provider = FakeProvider(
        [
            EmailProviderFetchResult(
                messages=[message_payload("msg-1")],
            )
        ]
    )
    sync_service = EmailSyncService(db=db_session, email_service=email_service)

    with pytest.raises(EmailSyncCancelledError):
        sync_service.sync_account(
            email_account_id=account.id,
            provider_client=provider,
            user_id=1,
            cancellation_check=lambda: True,
        )
