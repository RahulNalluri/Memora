from datetime import UTC, date, datetime, time

import pytest
from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.habit import (
    HabitNotFoundError,
    InvalidHabitStateTransitionError,
    InvalidHabitStatusError,
)
from backend.app.services.habit_completion import (
    HabitNotActiveError,
    InvalidHabitCompletionTransitionError,
)
from backend.app.services.habit_progress import (
    HabitProgressHabitNotFoundError,
)

from backend.app.services.habit_dashboard import (
    HabitDashboardCalculationError,
)

class FakeHabit:
    def __init__(
        self,
        habit_id: int = 1,
        title: str = "Exercise",
        status: str = "active",
    ) -> None:
        now = datetime.now()

        self.id = habit_id
        self.user_id = 1
        self.title = title
        self.description = None
        self.status = status
        self.frequency = "daily"
        self.schedule_mode = "fixed"
        self.target_count = 1
        self.days_of_week = []
        self.day_of_month = None
        self.monthly_overflow_policy = None
        self.start_date = date(2026, 6, 1)
        self.end_date = None
        self.timezone = "Asia/Kolkata"
        self.reminder_times = [time(7, 0)]
        self.current_streak = 2
        self.longest_streak = 5
        self.total_completions = 10
        self.source_message_id = None
        self.source_memory_id = None
        self.created_at = now
        self.updated_at = now
        self.paused_at = now if status == "paused" else None
        self.archived_at = now if status == "archived" else None
        self.habit_metadata = {}


class FakeCompletion:
    def __init__(
        self,
        completion_id: int = 1,
        habit_id: int = 1,
        status: str = "pending",
        completion_count: int = 0,
    ) -> None:
        now = datetime.now()

        self.id = completion_id
        self.habit_id = habit_id
        self.user_id = 1
        self.period_start = date(2026, 6, 23)
        self.period_end = date(2026, 6, 23)
        self.status = status
        self.completion_count = completion_count
        self.target_count_snapshot = 1
        self.completed_at = (
            now if status == "completed" else None
        )
        self.missed_at = (
            now if status == "missed" else None
        )
        self.note = None
        self.created_at = now
        self.updated_at = now
        self.completion_metadata = {}


def progress_payload() -> dict:
    return {
        "habit_id": 1,
        "user_id": 1,
        "as_of_date": date(2026, 6, 23),
        "habit_status": "active",
        "lifecycle_state": "active",
        "frequency": "daily",
        "schedule_mode": "fixed",
        "period_start": date(2026, 6, 23),
        "period_end": date(2026, 6, 23),
        "period_status": "pending",
        "completion_count": 1,
        "target_count": 2,
        "progress_percentage": 50,
        "current_streak": 2,
        "longest_streak": 5,
        "total_completed_periods": 3,
        "total_missed_periods": 1,
        "total_skipped_periods": 1,
        "total_tracked_periods": 5,
    }


def override_get_db():
    yield None


@pytest.fixture(autouse=True)
def override_database_dependency():
    app.dependency_overrides[get_db] = override_get_db

    try:
        yield
    finally:
        app.dependency_overrides.clear()


def test_list_habits_passes_filters(monkeypatch) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def list_habits(
            self,
            *,
            status=None,
            frequency=None,
            schedule_mode=None,
            include_archived=False,
            limit=50,
            user_id=None,
        ):
            assert status == "active"
            assert frequency == "daily"
            assert schedule_mode == "fixed"
            assert include_archived is True
            assert limit == 25
            assert user_id == 1

            return [FakeHabit()]

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.get(
        "/habits"
        "?status=active"
        "&frequency=daily"
        "&schedule_mode=fixed"
        "&include_archived=true"
        "&limit=25"
    )

    assert response.status_code == 200
    assert response.json()[0]["title"] == "Exercise"


def test_list_habits_returns_400_for_invalid_filter(
    monkeypatch,
) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def list_habits(self, **kwargs):
            raise InvalidHabitStatusError(
                "Invalid habit status: deleted"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.get("/habits?status=deleted")

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Invalid habit status: deleted"
    )


def test_create_habit_returns_created_habit(monkeypatch) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def create_habit(self, **kwargs):
            assert kwargs["title"] == "Exercise"
            assert kwargs["frequency"] == "weekly"
            assert kwargs["schedule_mode"] == "flexible"
            assert kwargs["target_count"] == 3
            assert kwargs["user_id"] == 1

            habit = FakeHabit()
            habit.frequency = "weekly"
            habit.schedule_mode = "flexible"
            habit.target_count = 3
            return habit

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.post(
        "/habits",
        json={
            "title": "Exercise",
            "frequency": "weekly",
            "schedule_mode": "flexible",
            "target_count": 3,
            "timezone": "Asia/Kolkata",
        },
    )

    assert response.status_code == 201
    assert response.json()["frequency"] == "weekly"
    assert response.json()["schedule_mode"] == "flexible"


def test_create_habit_rejects_invalid_payload() -> None:
    client = TestClient(app)
    response = client.post(
        "/habits",
        json={
            "title": "",
            "frequency": "yearly",
        },
    )

    assert response.status_code == 422


def test_get_habit_returns_habit(monkeypatch) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def get_habit(self, *, habit_id, user_id):
            assert habit_id == 1
            assert user_id == 1
            return FakeHabit()

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.get("/habits/1")

    assert response.status_code == 200
    assert response.json()["id"] == 1


def test_get_habit_returns_404_for_missing_habit(
    monkeypatch,
) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def get_habit(self, **kwargs):
            return None

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.get("/habits/999")

    assert response.status_code == 404


def test_update_habit_pauses_habit(monkeypatch) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def pause_habit(self, *, habit_id, user_id):
            assert habit_id == 1
            assert user_id == 1
            return FakeHabit(status="paused")

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.patch(
        "/habits/1",
        json={"action": "pause"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "paused"


def test_update_habit_returns_404_for_missing_habit(
    monkeypatch,
) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def pause_habit(self, **kwargs):
            raise HabitNotFoundError("Habit not found: 999")

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.patch(
        "/habits/999",
        json={"action": "pause"},
    )

    assert response.status_code == 404


def test_update_habit_returns_409_for_invalid_transition(
    monkeypatch,
) -> None:
    class FakeHabitService:
        def __init__(self, db) -> None:
            pass

        def resume_habit(self, **kwargs):
            raise InvalidHabitStateTransitionError(
                "Archived habits cannot be resumed"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitService",
        FakeHabitService,
    )

    client = TestClient(app)
    response = client.patch(
        "/habits/1",
        json={"action": "resume"},
    )

    assert response.status_code == 409


def test_get_or_create_completion_returns_completion(
    monkeypatch,
) -> None:
    class FakeCompletionService:
        def __init__(self, db) -> None:
            pass

        def get_or_create_completion(self, **kwargs):
            assert kwargs["habit_id"] == 1
            assert kwargs["period_date"] == date(2026, 6, 23)
            assert kwargs["initial_count"] == 0
            assert kwargs["user_id"] == 1

            return FakeCompletion()

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitCompletionService",
        FakeCompletionService,
    )

    client = TestClient(app)
    response = client.put(
        "/habits/1/completions",
        json={"period_date": "2026-06-23"},
    )

    assert response.status_code == 200
    assert response.json()["habit_id"] == 1
    assert response.json()["status"] == "pending"


def test_get_or_create_completion_returns_409_for_paused_habit(
    monkeypatch,
) -> None:
    class FakeCompletionService:
        def __init__(self, db) -> None:
            pass

        def get_or_create_completion(self, **kwargs):
            raise HabitNotActiveError("Habit is not active: 1")

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitCompletionService",
        FakeCompletionService,
    )

    client = TestClient(app)
    response = client.put(
        "/habits/1/completions",
        json={},
    )

    assert response.status_code == 409


def test_list_habit_completions_passes_filters(
    monkeypatch,
) -> None:
    class FakeCompletionService:
        def __init__(self, db) -> None:
            pass

        def list_completions(self, **kwargs):
            assert kwargs["habit_id"] == 1
            assert kwargs["status"] == "completed"
            assert kwargs["period_after"] == date(2026, 6, 1)
            assert kwargs["period_before"] == date(2026, 6, 30)
            assert kwargs["limit"] == 25
            assert kwargs["user_id"] == 1

            return [
                FakeCompletion(
                    status="completed",
                    completion_count=1,
                )
            ]

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitCompletionService",
        FakeCompletionService,
    )

    client = TestClient(app)
    response = client.get(
        "/habits/1/completions"
        "?status=completed"
        "&period_after=2026-06-01"
        "&period_before=2026-06-30"
        "&limit=25"
    )

    assert response.status_code == 200
    assert response.json()[0]["status"] == "completed"


def test_update_completion_applies_action(monkeypatch) -> None:
    class FakeCompletionService:
        def __init__(self, db) -> None:
            pass

        def get_completion(self, *, completion_id, user_id):
            return FakeCompletion(
                completion_id=completion_id,
                habit_id=1,
            )

        def apply_action(self, **kwargs):
            assert kwargs["action"] == "complete"
            assert kwargs["completion_id"] == 5
            assert kwargs["user_id"] == 1

            return FakeCompletion(
                completion_id=5,
                habit_id=1,
                status="completed",
                completion_count=1,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitCompletionService",
        FakeCompletionService,
    )

    client = TestClient(app)
    response = client.patch(
        "/habits/1/completions/5",
        json={"action": "complete"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"


def test_update_completion_rejects_wrong_habit(
    monkeypatch,
) -> None:
    class FakeCompletionService:
        def __init__(self, db) -> None:
            pass

        def get_completion(self, **kwargs):
            return FakeCompletion(
                completion_id=5,
                habit_id=2,
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitCompletionService",
        FakeCompletionService,
    )

    client = TestClient(app)
    response = client.patch(
        "/habits/1/completions/5",
        json={"action": "complete"},
    )

    assert response.status_code == 404


def test_update_completion_returns_409_for_invalid_transition(
    monkeypatch,
) -> None:
    class FakeCompletionService:
        def __init__(self, db) -> None:
            pass

        def get_completion(self, **kwargs):
            return FakeCompletion(
                completion_id=5,
                habit_id=1,
            )

        def apply_action(self, **kwargs):
            raise InvalidHabitCompletionTransitionError(
                "Reset the habit period before changing its count"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitCompletionService",
        FakeCompletionService,
    )

    client = TestClient(app)
    response = client.patch(
        "/habits/1/completions/5",
        json={"action": "increment"},
    )

    assert response.status_code == 409


def test_get_progress_is_read_only(monkeypatch) -> None:
    calls = {
        "calculate": 0,
        "refresh": 0,
    }

    class FakeProgressService:
        def __init__(self, db) -> None:
            pass

        def calculate_progress(self, **kwargs):
            calls["calculate"] += 1
            assert kwargs["habit_id"] == 1
            assert kwargs["as_of_date"] == date(2026, 6, 23)
            return progress_payload()

        def refresh_cached_progress(self, **kwargs):
            calls["refresh"] += 1
            return progress_payload()

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitProgressService",
        FakeProgressService,
    )

    client = TestClient(app)
    response = client.get(
        "/habits/1/progress?as_of_date=2026-06-23"
    )

    assert response.status_code == 200
    assert calls["calculate"] == 1
    assert calls["refresh"] == 0


def test_refresh_progress_uses_post_endpoint(monkeypatch) -> None:
    calls = {
        "calculate": 0,
        "refresh": 0,
    }

    class FakeProgressService:
        def __init__(self, db) -> None:
            pass

        def calculate_progress(self, **kwargs):
            calls["calculate"] += 1
            return progress_payload()

        def refresh_cached_progress(self, **kwargs):
            calls["refresh"] += 1
            assert kwargs["habit_id"] == 1
            assert kwargs["as_of_date"] == date(2026, 6, 23)
            return progress_payload()

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitProgressService",
        FakeProgressService,
    )

    client = TestClient(app)
    response = client.post(
        "/habits/1/progress/refresh"
        "?as_of_date=2026-06-23"
    )

    assert response.status_code == 200
    assert calls["calculate"] == 0
    assert calls["refresh"] == 1


def test_progress_returns_404_for_missing_habit(
    monkeypatch,
) -> None:
    class FakeProgressService:
        def __init__(self, db) -> None:
            pass

        def calculate_progress(self, **kwargs):
            raise HabitProgressHabitNotFoundError(
                "Habit not found: 999"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitProgressService",
        FakeProgressService,
    )

    client = TestClient(app)
    response = client.get("/habits/999/progress")

    assert response.status_code == 404
    
    
def dashboard_payload() -> dict:
    return {
        "as_of_date": date(2026, 6, 24),
        "generated_at": datetime(
            2026,
            6,
            24,
            10,
            0,
            tzinfo=UTC,
        ),
        "active_habits": 1,
        "due_on_date": 1,
        "completed_due": 0,
        "pending_due": 1,
        "missed_due": 0,
        "skipped_due": 0,
        "best_current_streak": 2,
        "total_completions": 10,
        "items": [
            {
                "habit_id": 1,
                "completion_id": None,
                "title": "Exercise",
                "frequency": "daily",
                "schedule_mode": "fixed",
                "timezone": "Asia/Kolkata",
                "period_start": date(2026, 6, 24),
                "period_end": date(2026, 6, 24),
                "status": "pending",
                "completion_count": 0,
                "target_count": 1,
                "progress_percentage": 0,
                "current_streak": 2,
                "longest_streak": 5,
                "reminder_times": [time(7, 0)],
            }
        ],
    }


def test_get_habit_dashboard_returns_dashboard(
    monkeypatch,
) -> None:
    class FakeDashboardService:
        def __init__(self, db) -> None:
            pass

        def get_dashboard(self, *, as_of_date, user_id):
            assert as_of_date == date(2026, 6, 24)
            assert user_id == 1
            return dashboard_payload()

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitDashboardService",
        FakeDashboardService,
    )

    client = TestClient(app)
    response = client.get(
        "/habits/dashboard?as_of_date=2026-06-24"
    )

    assert response.status_code == 200
    assert response.json()["active_habits"] == 1
    assert response.json()["due_on_date"] == 1
    assert response.json()["items"][0]["title"] == "Exercise"


def test_get_habit_dashboard_requires_as_of_date() -> None:
    client = TestClient(app)
    response = client.get("/habits/dashboard")

    assert response.status_code == 422


def test_get_habit_dashboard_rejects_invalid_date() -> None:
    client = TestClient(app)
    response = client.get(
        "/habits/dashboard?as_of_date=not-a-date"
    )

    assert response.status_code == 422


def test_get_habit_dashboard_returns_400_for_calculation_error(
    monkeypatch,
) -> None:
    class FakeDashboardService:
        def __init__(self, db) -> None:
            pass

        def get_dashboard(self, **kwargs):
            raise HabitDashboardCalculationError(
                "Unable to calculate habit dashboard"
            )

    monkeypatch.setattr(
        "backend.app.api.routes.habits.HabitDashboardService",
        FakeDashboardService,
    )

    client = TestClient(app)
    response = client.get(
        "/habits/dashboard?as_of_date=2026-06-24"
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Unable to calculate habit dashboard"
    )