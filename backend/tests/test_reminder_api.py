from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.reminder import (
    InvalidReminderDateRangeError,
    InvalidReminderPriorityError,
    InvalidReminderStatusError,
    ReminderNotFoundError,
    ReminderSourceNotFoundError,
)


class FakeReminder:
    def __init__(
        self,
        reminder_id: int,
        title: str,
        status: str = "pending",
        priority: str = "medium",
    ) -> None:
        now = datetime.now()
        due_at = now + timedelta(days=1)

        self.id = reminder_id
        self.user_id = 1
        self.title = title
        self.note = None
        self.status = status
        self.priority = priority
        self.due_at = due_at
        self.source_message_id = None
        self.source_memory_id = None
        self.created_at = now
        self.updated_at = now
        self.completed_at = None
        self.archived_at = None
        self.reminder_metadata = {}


def override_get_db():
    yield None


def future_datetime_iso() -> str:
    return (datetime.now() + timedelta(days=1)).isoformat()


def test_list_reminders_returns_reminders(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def list_reminders(
            self,
            status=None,
            priority=None,
            due_before=None,
            due_after=None,
            include_archived=False,
            limit=50,
            user_id=1,
        ):
            assert status is None
            assert priority is None
            assert due_before is None
            assert due_after is None
            assert include_archived is False
            assert limit == 50
            assert user_id == 1

            return [
                FakeReminder(reminder_id=1, title="Watch Fight Club"),
                FakeReminder(reminder_id=2, title="Submit fee"),
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/reminders")

        assert response.status_code == 200
        payload = response.json()

        assert len(payload) == 2
        assert payload[0]["title"] == "Watch Fight Club"
        assert payload[1]["title"] == "Submit fee"
    finally:
        app.dependency_overrides.clear()


def test_list_reminders_passes_filters(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def list_reminders(
            self,
            status=None,
            priority=None,
            due_before=None,
            due_after=None,
            include_archived=False,
            limit=50,
            user_id=1,
        ):
            assert status == "completed"
            assert priority == "high"
            assert due_before is not None
            assert due_after is not None
            assert include_archived is True
            assert limit == 25
            assert user_id == 1

            return [
                FakeReminder(
                    reminder_id=1,
                    title="Watch Fight Club",
                    status="completed",
                    priority="high",
                )
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    due_after = datetime.now().isoformat()
    due_before = (datetime.now() + timedelta(days=2)).isoformat()

    try:
        client = TestClient(app)
        response = client.get(
            "/reminders"
            f"?status=completed"
            f"&priority=high"
            f"&due_after={due_after}"
            f"&due_before={due_before}"
            f"&include_archived=true"
            f"&limit=25"
        )

        assert response.status_code == 200
        assert response.json()[0]["status"] == "completed"
    finally:
        app.dependency_overrides.clear()


def test_list_reminders_returns_400_for_invalid_status(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def list_reminders(self, **kwargs):
            raise InvalidReminderStatusError("Invalid reminder status: bad_status")

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/reminders?status=bad_status")

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid reminder status: bad_status"
    finally:
        app.dependency_overrides.clear()


def test_list_reminders_returns_400_for_invalid_priority(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def list_reminders(self, **kwargs):
            raise InvalidReminderPriorityError("Invalid reminder priority: critical")

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/reminders?priority=critical")

        assert response.status_code == 400
        assert response.json()["detail"] == "Invalid reminder priority: critical"
    finally:
        app.dependency_overrides.clear()


def test_list_reminders_returns_400_for_invalid_due_range(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def list_reminders(self, **kwargs):
            raise InvalidReminderDateRangeError(
                "Reminder due_after cannot be later than due_before"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/reminders")

        assert response.status_code == 400
        assert (
            response.json()["detail"]
            == "Reminder due_after cannot be later than due_before"
        )
    finally:
        app.dependency_overrides.clear()


def test_create_reminder_returns_created_reminder(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def create_reminder(
            self,
            title,
            due_at,
            note=None,
            priority="medium",
            source_message_id=None,
            source_memory_id=None,
            reminder_metadata=None,
            user_id=1,
        ):
            assert title == "Watch Fight Club"
            assert note == "Weekend movie reminder"
            assert priority == "high"
            assert source_message_id is None
            assert source_memory_id is None
            assert reminder_metadata == {"source": "manual"}
            assert user_id == 1

            return FakeReminder(
                reminder_id=1,
                title=title,
                priority=priority,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/reminders",
            json={
                "title": "Watch Fight Club",
                "note": "Weekend movie reminder",
                "due_at": future_datetime_iso(),
                "priority": "high",
                "reminder_metadata": {"source": "manual"},
            },
        )

        assert response.status_code == 201
        assert response.json()["title"] == "Watch Fight Club"
        assert response.json()["priority"] == "high"
    finally:
        app.dependency_overrides.clear()


def test_create_reminder_rejects_past_due_at() -> None:
    client = TestClient(app)

    response = client.post(
        "/reminders",
        json={
            "title": "Old reminder",
            "due_at": "2020-01-01T10:00:00",
        },
    )

    assert response.status_code == 422


def test_create_reminder_returns_404_for_missing_source(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def create_reminder(self, **kwargs):
            raise ReminderSourceNotFoundError("Source message not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/reminders",
            json={
                "title": "Watch Fight Club",
                "due_at": future_datetime_iso(),
                "source_message_id": 999,
            },
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Source message not found: 999"
    finally:
        app.dependency_overrides.clear()


def test_update_reminder_complete(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def mark_completed(self, reminder_id, user_id=1):
            assert reminder_id == 1
            assert user_id == 1
            return FakeReminder(
                reminder_id=1,
                title="Watch Fight Club",
                status="completed",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/reminders/1",
            json={"action": "complete"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "completed"
    finally:
        app.dependency_overrides.clear()


def test_update_reminder_mark_pending(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def mark_pending(self, reminder_id, user_id=1):
            assert reminder_id == 1
            assert user_id == 1
            return FakeReminder(
                reminder_id=1,
                title="Watch Fight Club",
                status="pending",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/reminders/1",
            json={"action": "mark_pending"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "pending"
    finally:
        app.dependency_overrides.clear()


def test_update_reminder_archive(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def archive_reminder(self, reminder_id, user_id=1):
            assert reminder_id == 1
            assert user_id == 1
            return FakeReminder(
                reminder_id=1,
                title="Watch Fight Club",
                status="archived",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/reminders/1",
            json={"action": "archive"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "archived"
    finally:
        app.dependency_overrides.clear()


def test_update_reminder_rejects_invalid_action() -> None:
    client = TestClient(app)

    response = client.patch(
        "/reminders/1",
        json={"action": "delete"},
    )

    assert response.status_code == 422


def test_update_reminder_returns_404_for_missing_reminder(monkeypatch) -> None:
    class FakeReminderService:
        def __init__(self, db) -> None:
            pass

        def mark_completed(self, reminder_id, user_id=1):
            raise ReminderNotFoundError("Reminder not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.reminders.ReminderService",
        FakeReminderService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/reminders/999",
            json={"action": "complete"},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Reminder not found: 999"
    finally:
        app.dependency_overrides.clear()