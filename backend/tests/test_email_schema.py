from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.email import (
    EmailAccountCreateRequest,
    EmailAccountListQuery,
    EmailAccountRead,
    EmailAccountUpdateRequest,
    EmailMessageCreateRequest,
    EmailMessageListQuery,
    EmailMessageRead,
    EmailMessageSearchQuery,
    EmailMessageUpdateRequest,
)


def aware_datetime() -> datetime:
    return datetime(2026, 6, 27, 9, 30, tzinfo=UTC)


def test_email_account_create_normalizes_provider_and_email() -> None:
    request = EmailAccountCreateRequest(
        provider=" GMAIL ",
        email_address=" Rahul@Example.COM ",
        display_name="  Rahul   Personal  ",
        sync_metadata={"history_id": "123"},
        provider_metadata={"label": "primary"},
    )

    assert request.provider == "gmail"
    assert request.email_address == "rahul@example.com"
    assert request.display_name == "Rahul Personal"
    assert request.sync_metadata == {"history_id": "123"}
    assert request.provider_metadata == {"label": "primary"}


def test_email_account_create_rejects_invalid_email() -> None:
    with pytest.raises(ValidationError):
        EmailAccountCreateRequest(
            provider="gmail",
            email_address="not-an-email",
        )


def test_email_account_create_rejects_sensitive_metadata() -> None:
    with pytest.raises(ValidationError):
        EmailAccountCreateRequest(
            provider="gmail",
            email_address="rahul@example.com",
            sync_metadata={"access_token": "secret"},
        )

    with pytest.raises(ValidationError):
        EmailAccountCreateRequest(
            provider="gmail",
            email_address="rahul@example.com",
            provider_metadata={"password": "secret"},
        )


def test_email_account_read_accepts_active_account() -> None:
    account = EmailAccountRead(
        id=1,
        user_id=1,
        provider="gmail",
        email_address="rahul@example.com",
        display_name="Rahul",
        status="active",
        last_synced_at=aware_datetime(),
        created_at=aware_datetime(),
        updated_at=aware_datetime(),
    )

    assert account.id == 1
    assert account.status == "active"
    assert account.archived_at is None


def test_email_account_read_rejects_active_account_with_archived_at() -> None:
    with pytest.raises(ValidationError):
        EmailAccountRead(
            id=1,
            user_id=1,
            provider="gmail",
            email_address="rahul@example.com",
            status="active",
            created_at=aware_datetime(),
            updated_at=aware_datetime(),
            archived_at=aware_datetime(),
        )


def test_email_account_read_requires_archived_at_for_archived_account() -> None:
    with pytest.raises(ValidationError):
        EmailAccountRead(
            id=1,
            user_id=1,
            provider="gmail",
            email_address="rahul@example.com",
            status="archived",
            created_at=aware_datetime(),
            updated_at=aware_datetime(),
        )


def test_email_account_list_query_normalizes_filters() -> None:
    query = EmailAccountListQuery(
        provider=" GMAIL ",
        status=" ACTIVE ",
        include_archived=True,
        limit=25,
    )

    assert query.provider == "gmail"
    assert query.status == "active"
    assert query.include_archived is True
    assert query.limit == 25


def test_email_account_update_request_normalizes_action() -> None:
    request = EmailAccountUpdateRequest(action=" RESTORE ")

    assert request.action == "restore"


def test_email_message_create_accepts_multi_account_message_data() -> None:
    request = EmailMessageCreateRequest(
        email_account_id=2,
        external_message_id=" msg-123 ",
        thread_id=" thread-1 ",
        subject="  Internship   Reply Needed  ",
        sender_name="  HR   Team  ",
        sender_email=" Careers@Company.COM ",
        received_at=aware_datetime(),
        category=" IMPORTANT ",
        category_confidence=0.92,
        status=" UNREAD ",
        importance_score=9,
        importance_reason="Sender asks for confirmation today.",
        is_action_required=True,
        action_due_at=aware_datetime(),
        summary="  Reply is needed for internship confirmation.  ",
        snippet="  Please confirm your availability.  ",
        email_url="https://mail.google.com/mail/u/0/#inbox/msg-123",
        has_attachments=True,
        attachment_count=2,
        email_metadata={"label_ids": ["INBOX", "IMPORTANT"]},
    )

    assert request.email_account_id == 2
    assert request.external_message_id == "msg-123"
    assert request.subject == "Internship Reply Needed"
    assert request.sender_name == "HR Team"
    assert request.sender_email == "careers@company.com"
    assert request.category == "important"
    assert request.status == "unread"
    assert request.is_action_required is True
    assert request.attachment_count == 2


def test_email_message_create_rejects_invalid_sender_email() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="bad-email",
            received_at=aware_datetime(),
        )


def test_email_message_create_requires_timezone_aware_received_at() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=datetime(2026, 6, 27, 9, 30),
        )


def test_email_message_create_rejects_invalid_category() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=aware_datetime(),
            category="not_real",
        )


def test_email_message_create_rejects_invalid_url() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=aware_datetime(),
            email_url="javascript:alert(1)",
        )


def test_email_message_create_rejects_sensitive_metadata() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=aware_datetime(),
            email_metadata={"refresh_token": "secret"},
        )


def test_email_message_create_rejects_attachment_count_without_flag() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=aware_datetime(),
            has_attachments=False,
            attachment_count=1,
        )


def test_email_message_create_requires_reason_for_action_required() -> None:
    with pytest.raises(ValidationError):
        EmailMessageCreateRequest(
            email_account_id=1,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=aware_datetime(),
            is_action_required=True,
        )


def test_email_message_read_accepts_read_message() -> None:
    message = EmailMessageRead(
        id=1,
        user_id=1,
        email_account_id=2,
        external_message_id="msg-123",
        subject="Hello",
        sender_email="sender@example.com",
        received_at=aware_datetime(),
        status="read",
        created_at=aware_datetime(),
        updated_at=aware_datetime(),
    )

    assert message.id == 1
    assert message.email_account_id == 2
    assert message.status == "read"


def test_email_message_read_requires_archived_at_for_archived_message() -> None:
    with pytest.raises(ValidationError):
        EmailMessageRead(
            id=1,
            user_id=1,
            email_account_id=2,
            external_message_id="msg-123",
            subject="Hello",
            sender_email="sender@example.com",
            received_at=aware_datetime(),
            status="archived",
            created_at=aware_datetime(),
            updated_at=aware_datetime(),
        )


def test_email_message_list_query_normalizes_filters_and_dates() -> None:
    query = EmailMessageListQuery(
        email_account_id=2,
        category=" IMPORTANT ",
        status=" UNREAD ",
        min_importance_score=7,
        sender_email=" Sender@Example.COM ",
        received_after=aware_datetime(),
        received_before=datetime(2026, 6, 28, 9, 30, tzinfo=UTC),
        include_archived=True,
        limit=20,
    )

    assert query.email_account_id == 2
    assert query.category == "important"
    assert query.status == "unread"
    assert query.sender_email == "sender@example.com"
    assert query.include_archived is True
    assert query.limit == 20


def test_email_message_list_query_rejects_invalid_date_range() -> None:
    with pytest.raises(ValidationError):
        EmailMessageListQuery(
            received_after=datetime(2026, 6, 28, 9, 30, tzinfo=UTC),
            received_before=datetime(2026, 6, 27, 9, 30, tzinfo=UTC),
        )


def test_email_message_search_query_normalizes_and_deduplicates_categories() -> None:
    query = EmailMessageSearchQuery(
        query="  internship   confirmation  ",
        categories=["important", "work", "important"],
        min_importance_score=6,
        received_after=aware_datetime(),
    )

    assert query.query == "internship confirmation"
    assert query.categories == ["important", "work"]
    assert query.min_importance_score == 6


def test_email_message_search_query_rejects_empty_query() -> None:
    with pytest.raises(ValidationError):
        EmailMessageSearchQuery(query="   ")


def test_email_message_update_request_normalizes_action() -> None:
    request = EmailMessageUpdateRequest(action=" MARK_IMPORTANT ")

    assert request.action == "mark_important"