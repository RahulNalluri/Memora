from datetime import datetime

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.task import TaskSourceNotFoundError


class FakeTask:
    def __init__(
        self,
        task_id: int,
        title: str,
        status: str = "pending",
        priority: str = "medium",
    ) -> None:
        now = datetime(2026, 6, 14, 10, 0, 0)

        self.id = task_id
        self.user_id = 1
        self.title = title
        self.description = None
        self.status = status
        self.priority = priority
        self.due_date = None
        self.category = None
        self.source_message_id = None
        self.source_memory_id = None
        self.created_at = now
        self.updated_at = now
        self.completed_at = None
        self.archived_at = None
        self.task_metadata = {}


def override_get_db():
    yield None


def test_list_tasks_returns_tasks(monkeypatch) -> None:
    class FakeTaskService:
        def __init__(self, db) -> None:
            pass

        def list_tasks(self, status=None, include_archived=False, user_id=1):
            assert status is None
            assert include_archived is False
            assert user_id == 1
            return [
                FakeTask(task_id=1, title="Submit assignment"),
                FakeTask(task_id=2, title="Read notes"),
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.tasks.TaskService",
        FakeTaskService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/tasks")

        assert response.status_code == 200
        payload = response.json()

        assert len(payload) == 2
        assert payload[0]["title"] == "Submit assignment"
        assert payload[1]["title"] == "Read notes"
    finally:
        app.dependency_overrides.clear()


def test_list_tasks_passes_filters(monkeypatch) -> None:
    class FakeTaskService:
        def __init__(self, db) -> None:
            pass

        def list_tasks(self, status=None, include_archived=False, user_id=1):
            assert status == "completed"
            assert include_archived is True
            assert user_id == 1
            return [
                FakeTask(
                    task_id=1,
                    title="Submit assignment",
                    status="completed",
                )
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.tasks.TaskService",
        FakeTaskService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/tasks?status=completed&include_archived=true")

        assert response.status_code == 200
        assert response.json()[0]["status"] == "completed"
    finally:
        app.dependency_overrides.clear()


def test_update_task_complete(monkeypatch) -> None:
    class FakeTaskService:
        def __init__(self, db) -> None:
            pass

        def mark_completed(self, task_id, user_id=1):
            assert task_id == 1
            assert user_id == 1
            return FakeTask(
                task_id=1,
                title="Submit assignment",
                status="completed",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.tasks.TaskService",
        FakeTaskService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/tasks/1",
            json={"action": "complete"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "completed"
    finally:
        app.dependency_overrides.clear()


def test_update_task_mark_pending(monkeypatch) -> None:
    class FakeTaskService:
        def __init__(self, db) -> None:
            pass

        def mark_pending(self, task_id, user_id=1):
            assert task_id == 1
            assert user_id == 1
            return FakeTask(
                task_id=1,
                title="Submit assignment",
                status="pending",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.tasks.TaskService",
        FakeTaskService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/tasks/1",
            json={"action": "mark_pending"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "pending"
    finally:
        app.dependency_overrides.clear()


def test_update_task_archive(monkeypatch) -> None:
    class FakeTaskService:
        def __init__(self, db) -> None:
            pass

        def archive_task(self, task_id, user_id=1):
            assert task_id == 1
            assert user_id == 1
            return FakeTask(
                task_id=1,
                title="Submit assignment",
                status="archived",
            )

    monkeypatch.setattr(
        "backend.app.api.routes.tasks.TaskService",
        FakeTaskService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/tasks/1",
            json={"action": "archive"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "archived"
    finally:
        app.dependency_overrides.clear()


def test_update_task_rejects_invalid_action() -> None:
    client = TestClient(app)

    response = client.patch(
        "/tasks/1",
        json={"action": "delete"},
    )

    assert response.status_code == 422


def test_update_task_returns_404_for_missing_task(monkeypatch) -> None:
    from backend.app.services.task import TaskNotFoundError

    class FakeTaskService:
        def __init__(self, db) -> None:
            pass

        def mark_completed(self, task_id, user_id=1):
            raise TaskNotFoundError("Task not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.tasks.TaskService",
        FakeTaskService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/tasks/999",
            json={"action": "complete"},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Task not found: 999"
    finally:
        app.dependency_overrides.clear()