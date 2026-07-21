from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.services.notification import NotificationNotFoundError, NotificationService
from backend.app.services.notification_delivery import (
    NotificationDeliveryOutcome,
    NotificationDeliveryService,
)


class FailingDeliveryProvider:
    def deliver(self, notification):
        return NotificationDeliveryOutcome(
            success=False,
            error_message="Provider failed",
        )


class CrashingDeliveryProvider:
    def deliver(self, notification):
        raise RuntimeError("Provider crashed")


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = TestingSessionLocal()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def test_get_due_notifications_returns_pending_due_notifications(db_session: Session) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    due_notification = notification_service.create_notification(
        title="Watch Fight Club",
        message="You said you wanted to watch Fight Club.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=5),
    )

    notification_service.create_notification(
        title="Future reminder",
        message="This should not be delivered yet.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now + timedelta(hours=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    due_notifications = delivery_service.get_due_notifications(now=now)

    assert [notification.id for notification in due_notifications] == [
        due_notification.id
    ]


def test_get_due_notifications_excludes_expired_notifications(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification_service.create_notification(
        title="Expired reminder",
        message="This reminder is already expired.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(hours=2),
        expires_at=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)

    assert delivery_service.get_due_notifications(now=now) == []


def test_get_due_notifications_excludes_non_pending_notifications(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Delivered reminder",
        message="This reminder was already delivered.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=5),
    )
    notification_service.mark_delivered(notification_id=notification.id)

    delivery_service = NotificationDeliveryService(db=db_session)

    assert delivery_service.get_due_notifications(now=now) == []


def test_get_due_notifications_respects_limit(db_session: Session) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    first = notification_service.create_notification(
        title="First reminder",
        message="First due reminder.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=10),
    )
    notification_service.create_notification(
        title="Second reminder",
        message="Second due reminder.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=5),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    due_notifications = delivery_service.get_due_notifications(now=now, limit=1)

    assert [notification.id for notification in due_notifications] == [first.id]


def test_deliver_notification_marks_in_app_notification_delivered(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Task reminder",
        message="Submit your assignment.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    delivered_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert delivered_notification.status == "delivered"
    assert delivered_notification.delivered_at is not None
    assert delivered_notification.delivery_attempts == 1
    assert delivered_notification.error_message is None


def test_deliver_notification_marks_system_notification_delivered(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="System notice",
        message="Daily briefing is ready.",
        notification_type="system",
        notification_channel="system",
        scheduled_for=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    delivered_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert delivered_notification.status == "delivered"
    assert delivered_notification.delivery_attempts == 1


def test_deliver_notification_marks_browser_notification_delivered(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Daily briefing ready",
        message="Open Memora to review your briefing.",
        notification_type="daily_briefing",
        notification_channel="browser",
        scheduled_for=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    delivered_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert delivered_notification.status == "delivered"
    assert delivered_notification.delivered_at is not None
    assert delivered_notification.delivery_attempts == 1


def test_deliver_notification_skips_future_notification(db_session: Session) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Future reminder",
        message="Do not deliver this early.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now + timedelta(hours=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    skipped_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert skipped_notification.status == "pending"
    assert skipped_notification.delivered_at is None
    assert skipped_notification.delivery_attempts == 0


def test_deliver_notification_marks_expired_notification_failed(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Expired reminder",
        message="This reminder expired before delivery.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(hours=2),
        expires_at=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    failed_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert failed_notification.status == "failed"
    assert failed_notification.error_message == "Notification expired before delivery"


def test_deliver_notification_marks_unsupported_channel_failed(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Email reminder",
        message="Email delivery is not configured yet.",
        notification_type="reminder",
        notification_channel="email",
        scheduled_for=now - timedelta(minutes=1),
        recipient="rahul@example.com",
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    failed_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert failed_notification.status == "failed"
    assert failed_notification.failed_at is not None
    assert failed_notification.last_attempted_at is not None
    assert failed_notification.delivery_attempts == 1
    assert failed_notification.error_message == "Delivery channel is not configured: email"


def test_deliver_notification_marks_provider_failure_failed(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Browser reminder",
        message="Browser provider failed.",
        notification_type="reminder",
        notification_channel="browser",
        scheduled_for=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(
        db=db_session,
        providers={"browser": FailingDeliveryProvider()},
    )
    failed_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert failed_notification.status == "failed"
    assert failed_notification.delivery_attempts == 1
    assert failed_notification.error_message == "Provider failed"


def test_deliver_due_notifications_marks_unexpected_provider_exception_failed(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Browser reminder",
        message="Provider will crash.",
        notification_type="reminder",
        notification_channel="browser",
        scheduled_for=now - timedelta(minutes=1),
    )

    delivery_service = NotificationDeliveryService(
        db=db_session,
        providers={"browser": CrashingDeliveryProvider()},
    )
    result = delivery_service.deliver_due_notifications(now=now)

    refreshed_notification = notification_service.get_notification(
        notification_id=notification.id,
    )

    assert result.failed_ids == [notification.id]
    assert refreshed_notification is not None
    assert refreshed_notification.status == "failed"
    assert refreshed_notification.delivery_attempts == 1
    assert refreshed_notification.error_message == "Unexpected delivery error: RuntimeError"


def test_deliver_notification_respects_retry_limit(db_session: Session) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    notification = notification_service.create_notification(
        title="Retry limited reminder",
        message="This should stop retrying.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=1),
    )

    notification.delivery_attempts = 3
    db_session.commit()
    db_session.refresh(notification)

    delivery_service = NotificationDeliveryService(
        db=db_session,
        max_delivery_attempts=3,
    )
    failed_notification = delivery_service.deliver_notification(
        notification_id=notification.id,
        now=now,
    )

    assert failed_notification.status == "failed"
    assert failed_notification.error_message == (
        "Notification exceeded maximum delivery attempts"
    )


def test_deliver_due_notifications_returns_delivery_summary(
    db_session: Session,
) -> None:
    now = datetime.now(UTC)
    notification_service = NotificationService(db=db_session)

    delivered = notification_service.create_notification(
        title="In-app reminder",
        message="This should be delivered.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now - timedelta(minutes=1),
    )

    failed = notification_service.create_notification(
        title="WhatsApp reminder",
        message="WhatsApp is not configured yet.",
        notification_type="reminder",
        notification_channel="whatsapp",
        scheduled_for=now - timedelta(minutes=1),
        recipient="+919999999999",
    )

    notification_service.create_notification(
        title="Future reminder",
        message="This should not be processed yet.",
        notification_type="reminder",
        notification_channel="in_app",
        scheduled_for=now + timedelta(hours=1),
    )

    delivery_service = NotificationDeliveryService(db=db_session)
    result = delivery_service.deliver_due_notifications(now=now)

    assert result.delivered_ids == [delivered.id]
    assert result.failed_ids == [failed.id]
    assert result.skipped_ids == []
    assert result.delivered_count == 1
    assert result.failed_count == 1
    assert result.skipped_count == 0
    assert result.total_processed == 2


def test_deliver_notification_rejects_missing_notification(db_session: Session) -> None:
    delivery_service = NotificationDeliveryService(db=db_session)

    with pytest.raises(NotificationNotFoundError):
        delivery_service.deliver_notification(notification_id=999)
