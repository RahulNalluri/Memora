from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from backend.app.core.datetime import INDIA_TIMEZONE, to_utc
from backend.app.schemas.notification import (
    NotificationCreateRequest,
    NotificationListQuery,
    NotificationRead,
    NotificationUpdateRequest,
)


def future_datetime() -> datetime:
    return datetime.now() + timedelta(hours=1)


def test_notification_update_request_normalizes_action() -> None:
    request = NotificationUpdateRequest(action=" MARK_READ ")

    assert request.action == "mark_read"


def test_notification_update_request_supports_mark_pending() -> None:
    request = NotificationUpdateRequest(action=" MARK_PENDING ")

    assert request.action == "mark_pending"


def test_notification_update_request_normalizes_error_message() -> None:
    request = NotificationUpdateRequest(
        action="mark_failed",
        error_message="  Provider timeout  ",
    )

    assert request.error_message == "Provider timeout"


def test_notification_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        NotificationUpdateRequest(action="delete")


def test_notification_create_request_accepts_valid_data() -> None:
    scheduled_for = future_datetime()
    expires_at = scheduled_for + timedelta(days=1)

    request = NotificationCreateRequest(
        title=" Watch Fight Club ",
        message=" You asked to watch Fight Club tomorrow evening. ",
        notification_type=" REMINDER ",
        notification_channel=" BROWSER ",
        priority=" HIGH ",
        scheduled_for=scheduled_for,
        expires_at=expires_at,
        recipient="  browser-session-1  ",
        source_reminder_id=10,
        source_message_id=5,
        source_task_id=None,
        source_habit_id=None,
        source_birthday_id=None,
        source_memory_id=20,
        notification_metadata={"delivery_hint": "pwa"},
    )

    assert request.title == "Watch Fight Club"
    assert request.message == "You asked to watch Fight Club tomorrow evening."
    assert request.notification_type == "reminder"
    assert request.notification_channel == "browser"
    assert request.priority == "high"
    assert request.scheduled_for == to_utc(
        scheduled_for,
        naive_timezone=INDIA_TIMEZONE,
    )
    assert request.expires_at == to_utc(
        expires_at,
        naive_timezone=INDIA_TIMEZONE,
    )
    assert request.recipient == "browser-session-1"
    assert request.source_reminder_id == 10
    assert request.source_memory_id == 20
    assert request.source_message_id == 5
    assert request.notification_metadata == {"delivery_hint": "pwa"}


def test_notification_create_request_defaults_channel_and_priority() -> None:
    request = NotificationCreateRequest(
        title="Daily briefing",
        message="Your briefing is ready.",
        notification_type="daily_briefing",
    )

    assert request.notification_channel == "in_app"
    assert request.priority == "medium"


def test_notification_create_request_converts_empty_recipient_to_none() -> None:
    request = NotificationCreateRequest(
        title="Daily briefing",
        message="Your briefing is ready.",
        notification_type="daily_briefing",
        recipient="   ",
    )

    assert request.recipient is None


def test_notification_create_request_rejects_empty_title() -> None:
    with pytest.raises(ValidationError):
        NotificationCreateRequest(
            title="   ",
            message="Message",
            notification_type="system",
        )


def test_notification_create_request_rejects_empty_message() -> None:
    with pytest.raises(ValidationError):
        NotificationCreateRequest(
            title="Title",
            message="   ",
            notification_type="system",
        )


def test_notification_create_request_rejects_invalid_type() -> None:
    with pytest.raises(ValidationError):
        NotificationCreateRequest(
            title="Title",
            message="Message",
            notification_type="news",
        )


def test_notification_create_request_rejects_invalid_channel() -> None:
    with pytest.raises(ValidationError):
        NotificationCreateRequest(
            title="Title",
            message="Message",
            notification_type="system",
            notification_channel="telegram",
        )


def test_notification_create_request_rejects_invalid_priority() -> None:
    with pytest.raises(ValidationError):
        NotificationCreateRequest(
            title="Title",
            message="Message",
            notification_type="system",
            priority="critical",
        )


def test_notification_list_query_defaults_and_filters() -> None:
    query = NotificationListQuery(
        status=" PENDING ",
        notification_type=" REMINDER ",
        notification_channel=" BROWSER ",
        priority=" HIGH ",
        include_archived=True,
        include_expired=True,
        limit=25,
    )

    assert query.status == "pending"
    assert query.notification_type == "reminder"
    assert query.notification_channel == "browser"
    assert query.priority == "high"
    assert query.include_archived is True
    assert query.include_expired is True
    assert query.limit == 25


def test_notification_list_query_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        NotificationListQuery(status="sent")


def test_notification_list_query_rejects_invalid_type() -> None:
    with pytest.raises(ValidationError):
        NotificationListQuery(notification_type="email")


def test_notification_list_query_rejects_invalid_channel() -> None:
    with pytest.raises(ValidationError):
        NotificationListQuery(notification_channel="telegram")


def test_notification_list_query_rejects_invalid_priority() -> None:
    with pytest.raises(ValidationError):
        NotificationListQuery(priority="critical")


def test_notification_list_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        NotificationListQuery(limit=101)


def test_notification_read_accepts_valid_data() -> None:
    now = datetime(2026, 6, 19, 10, 0, 0)
    scheduled_for = datetime(2026, 6, 19, 18, 0, 0)
    expires_at = datetime(2026, 6, 20, 18, 0, 0)

    notification = NotificationRead(
        id=1,
        user_id=1,
        title=" Watch Fight Club ",
        message=" You asked to watch Fight Club tomorrow evening. ",
        notification_type="reminder",
        notification_channel="browser",
        status="pending",
        priority="medium",
        scheduled_for=scheduled_for,
        expires_at=expires_at,
        delivered_at=None,
        read_at=None,
        archived_at=None,
        failed_at=None,
        last_attempted_at=None,
        delivery_attempts=0,
        error_message="   ",
        recipient=" browser-session-1 ",
        source_reminder_id=10,
        source_task_id=None,
        source_habit_id=None,
        source_message_id=5,
        source_birthday_id=None,
        source_memory_id=20,
        created_at=now,
        updated_at=now,
        notification_metadata={"delivery_hint": "pwa"},
    )

    assert notification.id == 1
    assert notification.title == "Watch Fight Club"
    assert notification.message == "You asked to watch Fight Club tomorrow evening."
    assert notification.notification_type == "reminder"
    assert notification.notification_channel == "browser"
    assert notification.status == "pending"
    assert notification.priority == "medium"
    assert notification.scheduled_for == datetime(
        2026, 6, 19, 23, 30, tzinfo=INDIA_TIMEZONE
    )
    assert notification.expires_at == datetime(
        2026, 6, 20, 23, 30, tzinfo=INDIA_TIMEZONE
    )
    assert notification.created_at == datetime(
        2026, 6, 19, 15, 30, tzinfo=INDIA_TIMEZONE
    )
    assert notification.updated_at == datetime(
        2026, 6, 19, 15, 30, tzinfo=INDIA_TIMEZONE
    )
    assert notification.delivery_attempts == 0
    assert notification.error_message is None
    assert notification.recipient == "browser-session-1"
    assert notification.source_reminder_id == 10
    assert notification.source_memory_id == 20
    assert notification.source_message_id == 5
    assert notification.notification_metadata == {"delivery_hint": "pwa"}


def test_notification_read_rejects_negative_delivery_attempts() -> None:
    now = datetime(2026, 6, 19, 10, 0, 0)

    with pytest.raises(ValidationError):
        NotificationRead(
            id=1,
            user_id=1,
            title="Title",
            message="Message",
            notification_type="system",
            notification_channel="in_app",
            status="pending",
            priority="medium",
            delivery_attempts=-1,
            created_at=now,
            updated_at=now,
        )


def test_notification_read_rejects_empty_title() -> None:
    now = datetime(2026, 6, 19, 10, 0, 0)

    with pytest.raises(ValidationError):
        NotificationRead(
            id=1,
            user_id=1,
            title="   ",
            message="Message",
            notification_type="system",
            notification_channel="in_app",
            status="pending",
            priority="medium",
            created_at=now,
            updated_at=now,
        )


def test_notification_read_rejects_invalid_status() -> None:
    now = datetime(2026, 6, 19, 10, 0, 0)

    with pytest.raises(ValidationError):
        NotificationRead(
            id=1,
            user_id=1,
            title="Title",
            message="Message",
            notification_type="system",
            notification_channel="in_app",
            status="sent",
            priority="medium",
            created_at=now,
            updated_at=now,
        )
