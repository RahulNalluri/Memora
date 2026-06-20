from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.notification import (
    InvalidNotificationChannelError,
    InvalidNotificationPriorityError,
    InvalidNotificationStatusError,
    InvalidNotificationTypeError,
    NotificationNotFoundError,
    NotificationSourceNotFoundError,
)


class FakeNotification:
    def __init__(
        self,
        notification_id: int,
        title: str,
        status: str = "pending",
        notification_type: str = "system",
        notification_channel: str = "in_app",
        priority: str = "medium",
    ) -> None:
        now = datetime.now()

        self.id = notification_id
        self.user_id = 1
        self.title = title
        self.message = "Notification message"
        self.notification_type = notification_type
        self.notification_channel = notification_channel
        self.status = status
        self.priority = priority
        self.scheduled_for = now + timedelta(hours=1)
        self.expires_at = None
        self.delivered_at = None
        self.read_at = None
        self.archived_at = None
        self.failed_at = None
        self.last_attempted_at = None
        self.delivery_attempts = 0
        self.error_message = None
        self.recipient = None
        self.source_message_id = None
        self.source_reminder_id = None
        self.source_task_id = None
        self.source_habit_id = None
        self.source_birthday_id = None
        self.source_memory_id = None
        self.created_at = now
        self.updated_at = now
        self.notification_metadata = {}


def override_get_db():
    yield None


def future_datetime_iso() -> str:
    return (datetime.now() + timedelta(hours=1)).isoformat()


def test_list_notifications_returns_notifications(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def list_notifications(
            self,
            status=None,
            notification_type=None,
            notification_channel=None,
            priority=None,
            include_archived=False,
            include_expired=False,
            limit=50,
            user_id=1,
        ):
            assert status is None
            assert notification_type is None
            assert notification_channel is None
            assert priority is None
            assert include_archived is False
            assert include_expired is False
            assert limit == 50
            assert user_id == 1

            return [
                FakeNotification(notification_id=1, title="Daily briefing"),
                FakeNotification(notification_id=2, title="Reminder"),
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/notifications")

        assert response.status_code == 200
        payload = response.json()

        assert len(payload) == 2
        assert payload[0]["title"] == "Daily briefing"
        assert payload[1]["title"] == "Reminder"
    finally:
        app.dependency_overrides.clear()


def test_list_notifications_passes_filters(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def list_notifications(
            self,
            status=None,
            notification_type=None,
            notification_channel=None,
            priority=None,
            include_archived=False,
            include_expired=False,
            limit=50,
            user_id=1,
        ):
            assert status == "pending"
            assert notification_type == "reminder"
            assert notification_channel == "browser"
            assert priority == "high"
            assert include_archived is True
            assert include_expired is True
            assert limit == 25
            assert user_id == 1

            return [
                FakeNotification(
                    notification_id=1,
                    title="Watch Fight Club",
                    notification_type="reminder",
                    notification_channel="browser",
                    priority="high",
                )
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/notifications"
            "?status=pending"
            "&notification_type=reminder"
            "&notification_channel=browser"
            "&priority=high"
            "&include_archived=true"
            "&include_expired=true"
            "&limit=25"
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload[0]["notification_type"] == "reminder"
        assert payload[0]["notification_channel"] == "browser"
        assert payload[0]["priority"] == "high"
    finally:
        app.dependency_overrides.clear()


def test_list_notifications_returns_400_for_invalid_status(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def list_notifications(self, *args, **kwargs):
            raise InvalidNotificationStatusError("Invalid notification status: sent")

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/notifications?status=sent")

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid notification status: sent"
    finally:
        app.dependency_overrides.clear()


def test_list_notifications_returns_400_for_invalid_channel(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def list_notifications(self, *args, **kwargs):
            raise InvalidNotificationChannelError(
                "Invalid notification channel: telegram"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/notifications?notification_channel=telegram")

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid notification channel: telegram"
    finally:
        app.dependency_overrides.clear()


def test_list_notifications_returns_400_for_invalid_type(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def list_notifications(self, *args, **kwargs):
            raise InvalidNotificationTypeError("Invalid notification type: news")

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/notifications?notification_type=news")

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid notification type: news"
    finally:
        app.dependency_overrides.clear()


def test_list_notifications_returns_400_for_invalid_priority(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def list_notifications(self, *args, **kwargs):
            raise InvalidNotificationPriorityError(
                "Invalid notification priority: critical"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/notifications?priority=critical")

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid notification priority: critical"
    finally:
        app.dependency_overrides.clear()


def test_list_notifications_rejects_invalid_limit() -> None:
    client = TestClient(app)

    response = client.get("/notifications?limit=101")

    assert response.status_code == 422


def test_create_notification_returns_created_notification(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def create_notification(
            self,
            title,
            message,
            notification_type,
            notification_channel="in_app",
            priority="medium",
            scheduled_for=None,
            expires_at=None,
            recipient=None,
            source_message_id=None,
            source_reminder_id=None,
            source_task_id=None,
            source_habit_id=None,
            source_birthday_id=None,
            source_memory_id=None,
            notification_metadata=None,
            user_id=1,
        ):
            assert title == "Watch Fight Club"
            assert message == "You asked to watch Fight Club."
            assert notification_type == "reminder"
            assert notification_channel == "browser"
            assert priority == "high"
            assert scheduled_for is not None
            assert expires_at is None
            assert recipient == "browser-session-1"
            assert source_reminder_id == 10
            assert notification_metadata == {"delivery_hint": "pwa"}
            assert user_id == 1

            return FakeNotification(
                notification_id=1,
                title=title,
                notification_type=notification_type,
                notification_channel=notification_channel,
                priority=priority,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/notifications",
            json={
                "title": "Watch Fight Club",
                "message": "You asked to watch Fight Club.",
                "notification_type": "reminder",
                "notification_channel": "browser",
                "priority": "high",
                "scheduled_for": future_datetime_iso(),
                "recipient": "browser-session-1",
                "source_reminder_id": 10,
                "notification_metadata": {"delivery_hint": "pwa"},
            },
        )

        assert response.status_code == 201
        payload = response.json()
        assert payload["title"] == "Watch Fight Club"
        assert payload["notification_type"] == "reminder"
        assert payload["notification_channel"] == "browser"
    finally:
        app.dependency_overrides.clear()


def test_create_notification_passes_expires_at(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def create_notification(
            self,
            title,
            message,
            notification_type,
            notification_channel="in_app",
            priority="medium",
            scheduled_for=None,
            expires_at=None,
            recipient=None,
            source_message_id=None,
            source_reminder_id=None,
            source_task_id=None,
            source_habit_id=None,
            source_birthday_id=None,
            source_memory_id=None,
            notification_metadata=None,
            user_id=1,
        ):
            assert expires_at is not None
            assert user_id == 1

            return FakeNotification(
                notification_id=1,
                title=title,
                notification_type=notification_type,
                notification_channel=notification_channel,
                priority=priority,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/notifications",
            json={
                "title": "Temporary notification",
                "message": "This notification expires soon.",
                "notification_type": "system",
                "expires_at": future_datetime_iso(),
            },
        )

        assert response.status_code == 201
        assert response.json()["title"] == "Temporary notification"
    finally:
        app.dependency_overrides.clear()


def test_create_notification_rejects_invalid_payload() -> None:
    client = TestClient(app)

    response = client.post(
        "/notifications",
        json={
            "title": "   ",
            "message": "Message",
            "notification_type": "system",
        },
    )

    assert response.status_code == 422


def test_create_notification_returns_404_for_missing_source(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def create_notification(self, *args, **kwargs):
            raise NotificationSourceNotFoundError("Source reminder not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/notifications",
            json={
                "title": "Watch Fight Club",
                "message": "Movie reminder",
                "notification_type": "reminder",
                "source_reminder_id": 999,
            },
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Source reminder not found: 999"
    finally:
        app.dependency_overrides.clear()


def test_update_notification_mark_delivered(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def mark_delivered(self, notification_id, user_id=1):
            assert notification_id == 1
            assert user_id == 1
            return FakeNotification(
                notification_id=1,
                title="Watch Fight Club",
                status="delivered",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/1",
            json={"action": "mark_delivered"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "delivered"
    finally:
        app.dependency_overrides.clear()


def test_update_notification_mark_read(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def mark_read(self, notification_id, user_id=1):
            assert notification_id == 1
            assert user_id == 1
            return FakeNotification(
                notification_id=1,
                title="Watch Fight Club",
                status="read",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/1",
            json={"action": "mark_read"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "read"
    finally:
        app.dependency_overrides.clear()


def test_update_notification_mark_pending(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def mark_pending(self, notification_id, user_id=1):
            assert notification_id == 1
            assert user_id == 1
            return FakeNotification(
                notification_id=1,
                title="Watch Fight Club",
                status="pending",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/1",
            json={"action": "mark_pending"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "pending"
    finally:
        app.dependency_overrides.clear()


def test_update_notification_archive(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def archive_notification(self, notification_id, user_id=1):
            assert notification_id == 1
            assert user_id == 1
            return FakeNotification(
                notification_id=1,
                title="Watch Fight Club",
                status="archived",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/1",
            json={"action": "archive"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "archived"
    finally:
        app.dependency_overrides.clear()


def test_update_notification_mark_failed(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def mark_failed(self, notification_id, error_message=None, user_id=1):
            assert notification_id == 1
            assert error_message == "Provider timeout"
            assert user_id == 1
            notification = FakeNotification(
                notification_id=1,
                title="Watch Fight Club",
                status="failed",
            )
            notification.error_message = error_message
            return notification

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/1",
            json={
                "action": "mark_failed",
                "error_message": "Provider timeout",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "failed"
        assert response.json()["error_message"] == "Provider timeout"
    finally:
        app.dependency_overrides.clear()


def test_update_notification_mark_failed_allows_missing_error_message(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def mark_failed(self, notification_id, error_message=None, user_id=1):
            assert notification_id == 1
            assert error_message is None
            assert user_id == 1
            return FakeNotification(
                notification_id=1,
                title="Watch Fight Club",
                status="failed",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/1",
            json={"action": "mark_failed"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "failed"
        assert response.json()["error_message"] is None
    finally:
        app.dependency_overrides.clear()


def test_update_notification_rejects_invalid_action() -> None:
    client = TestClient(app)

    response = client.patch(
        "/notifications/1",
        json={"action": "delete"},
    )

    assert response.status_code == 422


def test_update_notification_returns_404_for_missing_notification(monkeypatch) -> None:
    class FakeNotificationService:
        def __init__(self, db) -> None:
            pass

        def mark_read(self, notification_id, user_id=1):
            raise NotificationNotFoundError("Notification not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.notifications.NotificationService",
        FakeNotificationService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/notifications/999",
            json={"action": "mark_read"},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Notification not found: 999"
    finally:
        app.dependency_overrides.clear()