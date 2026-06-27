from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import EmailAccount, EmailMessage, User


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


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def create_email_account(
    db_session: Session,
    **overrides,
) -> EmailAccount:
    values = {
        "user_id": 1,
        "provider": "gmail",
        "email_address": "rahul@example.com",
        "display_name": "Rahul Personal",
        "sync_metadata": {"history_id": "123"},
        "provider_metadata": {"label": "primary"},
    }
    values.update(overrides)

    account = EmailAccount(**values)
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)

    return account


def create_email_message(
    db_session: Session,
    *,
    email_account_id: int,
    **overrides,
) -> EmailMessage:
    values = {
        "user_id": 1,
        "email_account_id": email_account_id,
        "external_message_id": "msg-123",
        "thread_id": "thread-1",
        "subject": "Internship confirmation needed",
        "sender_name": "Careers Team",
        "sender_email": "careers@example.com",
        "received_at": utc_now(),
        "category": "important",
        "category_confidence": 0.95,
        "status": "unread",
        "importance_score": 9,
        "importance_reason": "Sender asks for confirmation today.",
        "is_action_required": True,
        "action_due_at": utc_now(),
        "summary": "Reply is needed for internship confirmation.",
        "snippet": "Please confirm your availability.",
        "email_url": "https://mail.google.com/mail/u/0/#inbox/msg-123",
        "has_attachments": True,
        "attachment_count": 1,
        "provider_labels": ["INBOX", "IMPORTANT"],
        "email_metadata": {"safe_source": "test"},
    }
    values.update(overrides)

    message = EmailMessage(**values)
    db_session.add(message)
    db_session.commit()
    db_session.refresh(message)

    return message


def test_email_tables_are_created() -> None:
    table_names = set(Base.metadata.tables.keys())

    assert "email_accounts" in table_names
    assert "email_messages" in table_names


def test_create_two_email_accounts_for_same_user(
    db_session: Session,
) -> None:
    personal = create_email_account(
        db_session,
        provider="gmail",
        email_address="personal@example.com",
    )
    work = create_email_account(
        db_session,
        provider="gmail",
        email_address="work@example.com",
        display_name="Rahul Work",
    )

    assert personal.id is not None
    assert work.id is not None
    assert personal.id != work.id
    assert personal.user_id == work.user_id == 1


def test_user_relationship_contains_email_accounts(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    user = db_session.get(User, 1)

    assert user is not None
    assert account in user.email_accounts


def test_create_email_message_under_account(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    message = create_email_message(
        db_session,
        email_account_id=account.id,
    )

    assert message.id is not None
    assert message.email_account_id == account.id
    assert message.email_account.id == account.id
    assert message.user_id == 1
    assert message.category == "important"
    assert message.status == "unread"
    assert message.provider_labels == ["INBOX", "IMPORTANT"]


def test_user_relationship_contains_email_messages(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    message = create_email_message(
        db_session,
        email_account_id=account.id,
    )
    user = db_session.get(User, 1)

    assert user is not None
    assert message in user.email_messages


def test_duplicate_external_message_id_allowed_across_accounts(
    db_session: Session,
) -> None:
    personal = create_email_account(
        db_session,
        email_address="personal@example.com",
    )
    work = create_email_account(
        db_session,
        email_address="work@example.com",
    )

    first = create_email_message(
        db_session,
        email_account_id=personal.id,
        external_message_id="same-provider-id",
    )
    second = create_email_message(
        db_session,
        email_account_id=work.id,
        external_message_id="same-provider-id",
    )

    assert first.external_message_id == second.external_message_id
    assert first.email_account_id != second.email_account_id


def test_duplicate_external_message_id_rejected_inside_same_account(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)

    create_email_message(
        db_session,
        email_account_id=account.id,
        external_message_id="same-provider-id",
    )

    duplicate = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="same-provider-id",
        subject="Duplicate",
        sender_email="sender@example.com",
        received_at=utc_now(),
    )
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_duplicate_email_account_rejected_for_same_user_provider_address(
    db_session: Session,
) -> None:
    create_email_account(
        db_session,
        provider="gmail",
        email_address="rahul@example.com",
    )

    duplicate = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="rahul@example.com",
    )
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


@pytest.mark.parametrize(
    "provider",
    ["invalid", "", "google"],
)
def test_email_account_rejects_invalid_provider(
    db_session: Session,
    provider: str,
) -> None:
    account = EmailAccount(
        user_id=1,
        provider=provider,
        email_address=f"{provider or 'empty'}@example.com",
    )
    db_session.add(account)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_email_account_rejects_invalid_archive_state(
    db_session: Session,
) -> None:
    account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="archived@example.com",
        status="archived",
        archived_at=None,
    )
    db_session.add(account)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_archived_email_account_accepts_archived_timestamp(
    db_session: Session,
) -> None:
    account = create_email_account(
        db_session,
        email_address="archived@example.com",
        status="archived",
        archived_at=utc_now(),
    )

    assert account.status == "archived"
    assert account.archived_at is not None


@pytest.mark.parametrize(
    "category",
    ["invalid", "", "urgent"],
)
def test_email_message_rejects_invalid_category(
    db_session: Session,
    category: str,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id=f"msg-{category or 'empty'}",
        subject="Invalid category",
        sender_email="sender@example.com",
        received_at=utc_now(),
        category=category,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


@pytest.mark.parametrize(
    "status",
    ["invalid", "", "deleted"],
)
def test_email_message_rejects_invalid_status(
    db_session: Session,
    status: str,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id=f"msg-{status or 'empty'}",
        subject="Invalid status",
        sender_email="sender@example.com",
        received_at=utc_now(),
        status=status,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


@pytest.mark.parametrize(
    "importance_score",
    [-1, 11],
)
def test_email_message_rejects_invalid_importance_score(
    db_session: Session,
    importance_score: int,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id=f"msg-score-{importance_score}",
        subject="Invalid score",
        sender_email="sender@example.com",
        received_at=utc_now(),
        importance_score=importance_score,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


@pytest.mark.parametrize(
    "category_confidence",
    [-0.1, 1.1],
)
def test_email_message_rejects_invalid_category_confidence(
    db_session: Session,
    category_confidence: float,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id=f"msg-confidence-{category_confidence}",
        subject="Invalid confidence",
        sender_email="sender@example.com",
        received_at=utc_now(),
        category_confidence=category_confidence,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_action_required_email_requires_importance_reason(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="msg-action",
        subject="Needs action",
        sender_email="sender@example.com",
        received_at=utc_now(),
        is_action_required=True,
        importance_reason=None,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_attachment_count_requires_has_attachments(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="msg-attachment",
        subject="Has attachment",
        sender_email="sender@example.com",
        received_at=utc_now(),
        has_attachments=False,
        attachment_count=1,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_archived_message_requires_archived_timestamp(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)

    message = EmailMessage(
        user_id=1,
        email_account_id=account.id,
        external_message_id="msg-archived",
        subject="Archived",
        sender_email="sender@example.com",
        received_at=utc_now(),
        status="archived",
        archived_at=None,
    )
    db_session.add(message)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_archived_message_accepts_archived_timestamp(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)

    message = create_email_message(
        db_session,
        email_account_id=account.id,
        external_message_id="msg-archived-valid",
        status="archived",
        archived_at=utc_now(),
    )

    assert message.status == "archived"
    assert message.archived_at is not None


def test_deleting_email_account_cascades_messages(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    message = create_email_message(
        db_session,
        email_account_id=account.id,
    )
    message_id = message.id

    db_session.delete(account)
    db_session.commit()

    saved_message = db_session.scalar(
        select(EmailMessage).where(
            EmailMessage.id == message_id
        )
    )

    assert saved_message is None


def test_deleting_user_cascades_email_accounts_and_messages(
    db_session: Session,
) -> None:
    account = create_email_account(db_session)
    message = create_email_message(
        db_session,
        email_account_id=account.id,
    )
    account_id = account.id
    message_id = message.id

    user = db_session.get(User, 1)
    assert user is not None

    db_session.delete(user)
    db_session.commit()

    saved_account = db_session.scalar(
        select(EmailAccount).where(
            EmailAccount.id == account_id
        )
    )
    saved_message = db_session.scalar(
        select(EmailMessage).where(
            EmailMessage.id == message_id
        )
    )

    assert saved_account is None
    assert saved_message is None