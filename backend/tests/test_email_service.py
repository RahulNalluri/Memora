from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.services.email import (
    DuplicateEmailAccountError,
    DuplicateEmailMessageError,
    EmailAccountNotFoundError,
    EmailMessageNotFoundError,
    EmailService,
    InvalidEmailAccountDataError,
    InvalidEmailMessageCategoryError,
    InvalidEmailMessageDataError,
    InvalidEmailStateTransitionError,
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
    email_address: str = "rahul@example.com",
):
    return service.create_account(
        provider="gmail",
        email_address=email_address,
        display_name="Rahul",
        sync_metadata={"history_id": "100"},
        provider_metadata={"label": "primary"},
        user_id=1,
    )


def create_message(
    service: EmailService,
    *,
    email_account_id: int,
    external_message_id: str = "msg-123",
    subject: str = "Internship confirmation needed",
    category: str = "important",
    importance_score: int = 9,
    is_action_required: bool = True,
    received_at: datetime | None = None,
    summary: str = "Reply is needed for internship confirmation.",
    snippet: str = "Please confirm your availability.",
    thread_id: str | None = None,
):
    return service.create_message(
        email_account_id=email_account_id,
        external_message_id=external_message_id,
        thread_id=thread_id or f"thread-{external_message_id}",
        subject=subject,
        sender_name="Careers Team",
        sender_email="careers@example.com",
        received_at=received_at or aware_datetime(),
        category=category,
        category_confidence=0.95,
        status="unread",
        importance_score=importance_score,
        importance_reason=(
            "Sender asks for confirmation today."
            if is_action_required
            else None
        ),
        is_action_required=is_action_required,
        action_due_at=aware_datetime(),
        summary=summary,
        snippet=snippet,
        email_url="https://mail.google.com/mail/u/0/#inbox/msg-123",
        has_attachments=True,
        attachment_count=1,
        provider_labels=["INBOX", "IMPORTANT"],
        email_metadata={"safe_source": "test"},
        user_id=1,
    )


def test_create_account(db_session: Session) -> None:
    service = EmailService(db=db_session)

    account = create_account(service)

    assert account.id is not None
    assert account.provider == "gmail"
    assert account.email_address == "rahul@example.com"
    assert account.display_name == "Rahul"
    assert account.status == "active"
    assert account.sync_metadata == {"history_id": "100"}


def test_create_account_rejects_invalid_data(db_session: Session) -> None:
    service = EmailService(db=db_session)

    with pytest.raises(InvalidEmailAccountDataError):
        service.create_account(
            provider="gmail",
            email_address="not-an-email",
            user_id=1,
        )


def test_create_account_rejects_duplicate(db_session: Session) -> None:
    service = EmailService(db=db_session)
    create_account(service)

    with pytest.raises(DuplicateEmailAccountError):
        create_account(service)


def test_list_accounts_filters_status_and_provider(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    active = create_account(service, "active@example.com")
    archived = create_account(service, "archived@example.com")

    service.archive_account(email_account_id=archived.id, user_id=1)

    accounts = service.list_accounts(
        provider="gmail",
        status="active",
        user_id=1,
    )

    assert [account.id for account in accounts] == [active.id]


def test_account_state_transitions(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    paused = service.pause_account(email_account_id=account.id, user_id=1)
    assert paused.status == "paused"

    resumed = service.resume_account(email_account_id=account.id, user_id=1)
    assert resumed.status == "active"

    disconnected = service.disconnect_account(
        email_account_id=account.id,
        user_id=1,
    )
    assert disconnected.status == "disconnected"

    archived = service.archive_account(email_account_id=account.id, user_id=1)
    assert archived.status == "archived"
    assert archived.archived_at is not None

    restored = service.restore_account(email_account_id=account.id, user_id=1)
    assert restored.status == "active"
    assert restored.archived_at is None


def test_update_account_sync_state(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    updated = service.update_account_sync_state(
        email_account_id=account.id,
        sync_metadata={"history_id": "200"},
        provider_metadata={"sync_mode": "incremental"},
        last_synced_at=aware_datetime(),
        user_id=1,
    )

    assert updated.sync_metadata == {"history_id": "200"}
    assert updated.provider_metadata == {"sync_mode": "incremental"}
    assert updated.last_synced_at is not None


def test_create_message(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    message = create_message(service, email_account_id=account.id)

    assert message.id is not None
    assert message.email_account_id == account.id
    assert message.subject == "Internship confirmation needed"
    assert message.category == "important"
    assert message.importance_score == 9
    assert message.provider_labels == ["INBOX", "IMPORTANT"]


def test_delete_messages_for_account(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    other_account = create_account(service, "other@example.com")
    create_message(
        service,
        email_account_id=account.id,
        external_message_id="msg-1",
    )
    create_message(
        service,
        email_account_id=account.id,
        external_message_id="msg-2",
    )
    create_message(
        service,
        email_account_id=other_account.id,
        external_message_id="msg-3",
    )

    deleted_count = service.delete_messages_for_account(
        email_account_id=account.id,
        user_id=1,
    )

    assert deleted_count == 2
    assert service.list_messages(
        email_account_id=account.id,
        include_archived=True,
        user_id=1,
    ) == []
    assert len(
        service.list_messages(
            email_account_id=other_account.id,
            include_archived=True,
            user_id=1,
        )
    ) == 1


def test_create_message_rejects_missing_account(db_session: Session) -> None:
    service = EmailService(db=db_session)

    with pytest.raises(EmailAccountNotFoundError):
        create_message(service, email_account_id=999)


def test_create_message_rejects_archived_account(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    service.archive_account(email_account_id=account.id, user_id=1)

    with pytest.raises(InvalidEmailStateTransitionError):
        create_message(service, email_account_id=account.id)


def test_create_message_rejects_duplicate(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    create_message(service, email_account_id=account.id)

    with pytest.raises(DuplicateEmailMessageError):
        create_message(service, email_account_id=account.id)


def test_create_message_rejects_invalid_data(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    with pytest.raises(InvalidEmailMessageDataError):
        service.create_message(
            email_account_id=account.id,
            external_message_id="msg-123",
            subject="Bad date",
            sender_email="sender@example.com",
            received_at=datetime(2026, 6, 27, 9, 30),
            user_id=1,
        )


def test_upsert_message_creates_then_updates(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    created = service.upsert_message(
        email_account_id=account.id,
        external_message_id="msg-upsert",
        subject="Original subject",
        sender_email="sender@example.com",
        received_at=aware_datetime(),
        summary="Original summary",
        user_id=1,
    )

    updated = service.upsert_message(
        email_account_id=account.id,
        external_message_id="msg-upsert",
        subject="Updated subject",
        sender_email="sender@example.com",
        received_at=aware_datetime(),
        summary="Updated summary",
        category="important",
        importance_score=8,
        user_id=1,
    )

    assert updated.id == created.id
    assert updated.subject == "Updated subject"
    assert updated.summary == "Updated summary"
    assert updated.category == "important"
    assert updated.importance_score == 8


def test_bulk_upsert_messages_inserts_and_updates(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    existing = create_message(
        service,
        email_account_id=account.id,
        external_message_id="existing",
        subject="Original subject",
    )

    result = service.bulk_upsert_messages(
        email_account_id=account.id,
        message_payloads=[
            {
                "external_message_id": "existing",
                "subject": "Updated subject",
                "sender_email": "careers@example.com",
                "received_at": aware_datetime(),
                "summary": "Updated summary",
            },
            {
                "external_message_id": "new",
                "subject": "New subject",
                "sender_email": "new@example.com",
                "received_at": aware_datetime(),
                "provider_labels": ["INBOX", "INBOX", "WORK"],
            },
        ],
        user_id=1,
    )
    updated = service.get_message(
        email_message_id=existing.id,
        user_id=1,
    )
    created = service.get_message_by_external_id(
        email_account_id=account.id,
        external_message_id="new",
        user_id=1,
    )

    assert result.inserted_count == 1
    assert result.updated_count == 1
    assert result.failed_count == 0
    assert updated is not None
    assert updated.subject == "Updated subject"
    assert updated.summary == "Updated summary"
    assert created is not None
    assert created.provider_labels == ["INBOX", "WORK"]


def test_bulk_upsert_messages_skips_invalid_payloads(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    result = service.bulk_upsert_messages(
        email_account_id=account.id,
        message_payloads=[
            {
                "external_message_id": "invalid",
                "subject": "Invalid timestamp",
                "sender_email": "sender@example.com",
                "received_at": datetime(2026, 6, 27, 9, 30),
            },
            {
                "external_message_id": "valid",
                "subject": "Valid timestamp",
                "sender_email": "sender@example.com",
                "received_at": aware_datetime(),
            },
        ],
        user_id=1,
    )

    assert result.inserted_count == 1
    assert result.updated_count == 0
    assert result.failed_count == 1
    assert result.failures[0].external_message_id == "invalid"
    assert (
        service.get_message_by_external_id(
            email_account_id=account.id,
            external_message_id="valid",
            user_id=1,
        )
        is not None
    )


def test_bulk_upsert_messages_handles_duplicate_payload_in_same_batch(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    result = service.bulk_upsert_messages(
        email_account_id=account.id,
        message_payloads=[
            {
                "external_message_id": "same",
                "subject": "First subject",
                "sender_email": "sender@example.com",
                "received_at": aware_datetime(),
            },
            {
                "external_message_id": "same",
                "subject": "Latest subject",
                "sender_email": "sender@example.com",
                "received_at": aware_datetime(),
            },
        ],
        user_id=1,
    )
    message = service.get_message_by_external_id(
        email_account_id=account.id,
        external_message_id="same",
        user_id=1,
    )

    assert result.inserted_count == 1
    assert result.updated_count == 0
    assert result.failed_count == 0
    assert message is not None
    assert message.subject == "Latest subject"


def test_update_message_updates_metadata_and_labels(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    message = create_message(service, email_account_id=account.id)

    updated = service.update_message(
        email_message_id=message.id,
        summary="Updated summary",
        provider_labels=["INBOX", "WORK"],
        email_metadata={"safe_source": "updated"},
        user_id=1,
    )

    assert updated.summary == "Updated summary"
    assert updated.provider_labels == ["INBOX", "WORK"]
    assert updated.email_metadata == {"safe_source": "updated"}


def test_get_message_returns_none_for_wrong_user(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    message = create_message(service, email_account_id=account.id)

    assert service.get_message(email_message_id=message.id, user_id=999) is None


def test_list_messages_filters_by_account_category_status_and_score(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    first_account = create_account(service, "first@example.com")
    second_account = create_account(service, "second@example.com")

    first = create_message(
        service,
        email_account_id=first_account.id,
        external_message_id="msg-first",
        category="important",
        importance_score=9,
    )
    create_message(
        service,
        email_account_id=second_account.id,
        external_message_id="msg-second",
        category="work",
        importance_score=5,
        is_action_required=False,
    )

    messages = service.list_messages(
        email_account_id=first_account.id,
        category="important",
        status="unread",
        min_importance_score=7,
        user_id=1,
    )

    assert [message.id for message in messages] == [first.id]


def test_list_messages_excludes_archived_by_default(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    active = create_message(
        service,
        email_account_id=account.id,
        external_message_id="active",
    )
    archived = create_message(
        service,
        email_account_id=account.id,
        external_message_id="archived",
    )

    service.archive_message(email_message_id=archived.id, user_id=1)

    messages = service.list_messages(user_id=1)

    assert [message.id for message in messages] == [active.id]


def test_search_messages_searches_subject_sender_summary_and_reason(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    internship = create_message(
        service,
        email_account_id=account.id,
        external_message_id="internship",
        subject="Internship confirmation needed",
        importance_score=9,
    )
    create_message(
        service,
        email_account_id=account.id,
        external_message_id="newsletter",
        subject="Weekly newsletter",
        category="newsletter",
        importance_score=1,
        is_action_required=False,
    )

    results = service.search_messages(
        query_text="confirmation",
        categories=["important"],
        min_importance_score=7,
        user_id=1,
    )

    assert [message.id for message in results] == [internship.id]


def test_search_messages_rejects_empty_query(db_session: Session) -> None:
    service = EmailService(db=db_session)

    with pytest.raises(InvalidEmailMessageDataError):
        service.search_messages(query_text="   ", user_id=1)


def test_thread_helpers(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    first = create_message(
        service,
        email_account_id=account.id,
        external_message_id="thread-1-a",
        thread_id="thread-1",
        subject="Thread first",
        received_at=aware_datetime(day=26, hour=9),
    )
    second = create_message(
        service,
        email_account_id=account.id,
        external_message_id="thread-1-b",
        thread_id="thread-1",
        subject="Thread second",
        received_at=aware_datetime(day=27, hour=9),
    )

    messages = service.list_thread_messages(
        thread_id="thread-1",
        email_account_id=account.id,
        user_id=1,
    )
    latest = service.get_latest_thread_message(
        thread_id="thread-1",
        email_account_id=account.id,
        user_id=1,
    )
    count = service.count_thread_messages(
        thread_id="thread-1",
        email_account_id=account.id,
        user_id=1,
    )

    assert [message.id for message in messages] == [first.id, second.id]
    assert latest is not None
    assert latest.id == second.id
    assert count == 2


def test_daily_briefing_messages_prioritize_action_required_and_important(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    important = create_message(
        service,
        email_account_id=account.id,
        external_message_id="important",
        category="important",
        importance_score=8,
        is_action_required=False,
    )
    action_required = create_message(
        service,
        email_account_id=account.id,
        external_message_id="action",
        category="work",
        importance_score=7,
        is_action_required=True,
    )
    spam = create_message(
        service,
        email_account_id=account.id,
        external_message_id="spam",
        category="spam",
        importance_score=10,
        is_action_required=False,
    )

    messages = service.list_daily_briefing_messages(user_id=1)

    assert [message.id for message in messages] == [
        action_required.id,
        important.id,
    ]
    assert spam.id not in [message.id for message in messages]


def test_daily_briefing_messages_use_only_selected_active_accounts(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    selected_account = create_account(service, "selected@example.com")
    other_account = create_account(service, "other@example.com")

    selected_message = create_message(
        service,
        email_account_id=selected_account.id,
        external_message_id="selected-important",
        category="important",
        importance_score=9,
    )
    create_message(
        service,
        email_account_id=other_account.id,
        external_message_id="other-important",
        category="important",
        importance_score=10,
    )

    messages = service.list_daily_briefing_messages(
        email_account_ids=[selected_account.id],
        user_id=1,
    )

    assert [message.id for message in messages] == [selected_message.id]


def test_daily_briefing_messages_return_none_for_empty_selection(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    create_message(
        service,
        email_account_id=account.id,
        external_message_id="important",
        category="important",
        importance_score=9,
    )

    messages = service.list_daily_briefing_messages(
        email_account_ids=[],
        user_id=1,
    )

    assert messages == []


def test_daily_briefing_messages_include_application_opportunities(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    opportunity = create_message(
        service,
        email_account_id=account.id,
        external_message_id="internship-opportunity",
        category="work",
        importance_score=2,
        subject="Internship application deadline",
    )

    messages = service.list_daily_briefing_messages(user_id=1)

    assert [message.id for message in messages] == [opportunity.id]


def test_daily_briefing_messages_include_stipend_opportunities(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    opportunity = create_message(
        service,
        email_account_id=account.id,
        external_message_id="stipend-opportunity",
        category="newsletter",
        importance_score=4,
        subject="Earn stipend up to INR 25,000",
    )

    messages = service.list_daily_briefing_messages(user_id=1)

    assert [message.id for message in messages] == [opportunity.id]


def test_daily_briefing_messages_include_unread_promotional_offers(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    offer = create_message(
        service,
        email_account_id=account.id,
        external_message_id="promotional-offer",
        category="promotion",
        importance_score=1,
        subject="Member discount available",
    )

    messages = service.list_daily_briefing_messages(user_id=1)

    assert [message.id for message in messages] == [offer.id]


def test_daily_briefing_excludes_generic_promotional_email(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    create_message(
        service,
        email_account_id=account.id,
        external_message_id="generic-promotion",
        category="promotion",
        importance_score=2,
        is_action_required=False,
        subject="A new way to use AI",
        summary="Product news from this week.",
        snippet="Read the latest product newsletter.",
    )

    messages = service.list_daily_briefing_messages(user_id=1)

    assert messages == []


def test_daily_briefing_excludes_read_mail_without_pending_action(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    read_message = create_message(
        service,
        email_account_id=account.id,
        external_message_id="read-important",
        category="important",
        importance_score=9,
        is_action_required=False,
    )
    action_message = create_message(
        service,
        email_account_id=account.id,
        external_message_id="read-action",
        category="work",
        importance_score=7,
        is_action_required=True,
    )
    service.mark_message_read(
        email_message_id=read_message.id,
        user_id=1,
    )
    service.mark_message_read(
        email_message_id=action_message.id,
        user_id=1,
    )

    messages = service.list_daily_briefing_messages(user_id=1)

    assert [message.id for message in messages] == [action_message.id]


def test_count_helpers(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    create_message(
        service,
        email_account_id=account.id,
        external_message_id="unread-important",
        category="important",
        importance_score=9,
        is_action_required=True,
    )
    read = create_message(
        service,
        email_account_id=account.id,
        external_message_id="read-work",
        category="work",
        importance_score=8,
        is_action_required=False,
    )
    service.mark_message_read(email_message_id=read.id, user_id=1)

    assert service.count_unread(user_id=1) == 1
    assert service.count_action_required(user_id=1) == 1
    assert service.count_high_priority(user_id=1) == 2
    assert service.count_by_category(category="important", user_id=1) == 1


def test_get_email_stats_returns_dashboard_counts(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    other_account = create_account(service, "other@example.com")

    create_message(
        service,
        email_account_id=account.id,
        external_message_id="unread-important",
        category="important",
        importance_score=9,
        is_action_required=True,
        received_at=aware_datetime(day=27),
    )
    read_work = create_message(
        service,
        email_account_id=account.id,
        external_message_id="read-work",
        category="work",
        importance_score=8,
        is_action_required=False,
        received_at=aware_datetime(day=27, hour=11),
    )
    archived = create_message(
        service,
        email_account_id=account.id,
        external_message_id="archived",
        category="newsletter",
        importance_score=3,
        is_action_required=False,
        received_at=aware_datetime(day=26),
    )
    create_message(
        service,
        email_account_id=other_account.id,
        external_message_id="other-account",
        category="important",
        importance_score=10,
        is_action_required=True,
        received_at=aware_datetime(day=27),
    )
    service.mark_message_read(email_message_id=read_work.id, user_id=1)
    service.archive_message(email_message_id=archived.id, user_id=1)

    stats = service.get_email_stats(
        email_account_id=account.id,
        today_start=aware_datetime(day=27, hour=0),
        today_end=aware_datetime(day=27, hour=23),
        user_id=1,
    )

    assert stats["email_account_id"] == account.id
    assert stats["total_count"] == 2
    assert stats["unread_count"] == 1
    assert stats["action_required_count"] == 1
    assert stats["high_priority_count"] == 2
    assert stats["today_count"] == 2
    assert stats["archived_count"] == 1
    assert stats["by_category"] == [
        {"category": "important", "count": 1},
        {"category": "work", "count": 1},
    ]


def test_message_state_transitions(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    message = create_message(service, email_account_id=account.id)

    read = service.mark_message_read(email_message_id=message.id, user_id=1)
    assert read.status == "read"

    unread = service.mark_message_unread(email_message_id=message.id, user_id=1)
    assert unread.status == "unread"

    important = service.mark_message_important(
        email_message_id=message.id,
        importance_reason="User marked as important.",
        user_id=1,
    )
    assert important.category == "important"
    assert important.importance_score >= 8
    assert important.importance_reason == "User marked as important."

    other = service.mark_message_other(email_message_id=message.id, user_id=1)
    assert other.category == "other"
    assert other.importance_score <= 5
    assert other.is_action_required is False

    archived = service.archive_message(email_message_id=message.id, user_id=1)
    assert archived.status == "archived"
    assert archived.archived_at is not None

    restored = service.restore_message(email_message_id=message.id, user_id=1)
    assert restored.status == "unread"
    assert restored.archived_at is None


def test_missing_message_actions_raise_not_found(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)

    with pytest.raises(EmailMessageNotFoundError):
        service.archive_message(email_message_id=999, user_id=1)


def test_invalid_category_filter_raises_error(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)

    with pytest.raises(InvalidEmailMessageCategoryError):
        service.list_messages(category="urgent", user_id=1)


def test_received_date_filters(db_session: Session) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    older = create_message(
        service,
        email_account_id=account.id,
        external_message_id="older",
        received_at=aware_datetime(day=26, hour=8),
        is_action_required=False,
    )
    newer = create_message(
        service,
        email_account_id=account.id,
        external_message_id="newer",
        received_at=aware_datetime(day=27, hour=8),
        is_action_required=False,
    )

    messages = service.list_messages(
        received_after=aware_datetime(day=27, hour=0),
        user_id=1,
    )

    assert [message.id for message in messages] == [newer.id]
    assert older.id not in [message.id for message in messages]


def test_update_account_sync_state_rejects_archived_account(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)

    service.archive_account(email_account_id=account.id, user_id=1)

    with pytest.raises(InvalidEmailStateTransitionError):
        service.update_account_sync_state(
            email_account_id=account.id,
            sync_metadata={"history_id": "300"},
            user_id=1,
        )


def test_mark_unread_rejects_archived_message(
    db_session: Session,
) -> None:
    service = EmailService(db=db_session)
    account = create_account(service)
    message = create_message(service, email_account_id=account.id)

    service.archive_message(email_message_id=message.id, user_id=1)

    with pytest.raises(InvalidEmailStateTransitionError):
        service.mark_message_unread(email_message_id=message.id, user_id=1)
