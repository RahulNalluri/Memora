from datetime import UTC, date, datetime

import pytest

from backend.app.scheduler.jobs import daily_briefing_jobs
from backend.app.scheduler.jobs.daily_briefing_jobs import (
    DailyBriefingJobResult,
    DueDailyBriefingsJobResult,
    run_daily_briefing_job,
    run_due_daily_briefings_job,
)


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True

    def rollback(self) -> None:
        return None


class FakeBriefing:
    id = 10
    user_id = 1
    briefing_date = date(2026, 6, 25)
    status = "generated"


class FakeNotification:
    id = 99


class FakeRunResult:
    briefing = FakeBriefing()
    notification = FakeNotification()
    created_new_briefing = True
    reused_existing_briefing = False


class FakeDailyBriefingOrchestratorService:
    calls: list[dict] = []
    should_raise: bool = False
    fail_user_ids: set[int] = set()

    def __init__(self, db) -> None:
        self.db = db

    def generate_daily_briefing(self, **kwargs):
        self.__class__.calls.append(kwargs)

        if (
            self.__class__.should_raise
            or kwargs.get("user_id") in self.__class__.fail_user_ids
        ):
            raise RuntimeError("daily briefing failure")

        return FakeRunResult()


@pytest.fixture(autouse=True)
def reset_fake_service() -> None:
    FakeDailyBriefingOrchestratorService.calls = []
    FakeDailyBriefingOrchestratorService.should_raise = False
    FakeDailyBriefingOrchestratorService.fail_user_ids = set()


def test_daily_briefing_job_calls_orchestrator(
    monkeypatch,
) -> None:
    session = FakeSession()

    monkeypatch.setattr(
        daily_briefing_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingOrchestratorService",
        FakeDailyBriefingOrchestratorService,
    )

    result = run_daily_briefing_job(
        briefing_date=date(2026, 6, 25),
        execution_time=datetime(2026, 6, 25, 1, 30, tzinfo=UTC),
        timezone="Asia/Kolkata",
        user_id=1,
    )

    assert isinstance(result, DailyBriefingJobResult)
    assert result.briefing_id == 10
    assert result.notification_id == 99
    assert result.status == "generated"
    assert session.closed is True

    assert FakeDailyBriefingOrchestratorService.calls == [
        {
            "briefing_date": date(2026, 6, 25),
            "user_id": 1,
            "timezone": "Asia/Kolkata",
            "notification_channel": "in_app",
            "force_regenerate": False,
        }
    ]


def test_daily_briefing_job_uses_execution_date_when_date_missing(
    monkeypatch,
) -> None:
    session = FakeSession()

    monkeypatch.setattr(
        daily_briefing_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingOrchestratorService",
        FakeDailyBriefingOrchestratorService,
    )

    run_daily_briefing_job(
        execution_time=datetime(2026, 6, 25, 1, 30, tzinfo=UTC),
        timezone="Asia/Kolkata",
    )

    assert FakeDailyBriefingOrchestratorService.calls[0][
        "briefing_date"
    ] == date(2026, 6, 25)
    assert session.closed is True


def test_daily_briefing_job_closes_session_on_error(
    monkeypatch,
) -> None:
    session = FakeSession()

    monkeypatch.setattr(
        daily_briefing_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingOrchestratorService",
        FakeDailyBriefingOrchestratorService,
    )
    FakeDailyBriefingOrchestratorService.should_raise = True

    with pytest.raises(RuntimeError, match="daily briefing failure"):
        run_daily_briefing_job(
            execution_time=datetime(2026, 6, 25, 1, 30, tzinfo=UTC),
        )

    assert session.closed is True


def test_scheduler_registers_daily_briefing_job() -> None:
    from backend.app.scheduler.scheduler import (
        DAILY_BRIEFING_JOB_ID,
        create_scheduler,
    )

    scheduler = create_scheduler(
        notification_delivery_interval_seconds=60,
        habit_maintenance_interval_minutes=60,
        birthday_notification_interval_minutes=60,
        daily_briefing_interval_minutes=2,
        daily_briefing_batch_size=25,
        daily_briefing_max_batches=4,
    )

    try:
        job = scheduler.get_job(DAILY_BRIEFING_JOB_ID)

        assert job is not None
        assert job.id == DAILY_BRIEFING_JOB_ID
        assert job.func is run_due_daily_briefings_job
        assert job.kwargs == {
            "batch_size": 25,
            "max_batches": 4,
        }
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)


class FakePreference:
    def __init__(
        self,
        preference_id: int,
        user_id: int,
        notification_channel: str = "in_app",
    ) -> None:
        self.id = preference_id
        self.user_id = user_id
        self.timezone = "Asia/Kolkata"
        self.notification_channel = notification_channel


class FakeDailyBriefingPreferenceService:
    preferences = [
        FakePreference(1, 1, "push"),
        FakePreference(2, 2, "email"),
    ]
    marked_user_ids: list[int] = []

    def __init__(self, db) -> None:
        self.db = db

    def list_due_preferences(
        self,
        *,
        after_preference_id=None,
        limit=100,
        **kwargs,
    ):
        matching = [
            preference
            for preference in self.__class__.preferences
            if (
                after_preference_id is None
                or preference.id > after_preference_id
            )
        ]
        return matching[:limit]

    def mark_generated(self, *, user_id: int, **kwargs):
        self.__class__.marked_user_ids.append(user_id)


def test_due_daily_briefings_job_processes_preferences_in_pages(
    monkeypatch,
) -> None:
    session = FakeSession()
    FakeDailyBriefingPreferenceService.marked_user_ids = []
    monkeypatch.setattr(
        daily_briefing_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingPreferenceService",
        FakeDailyBriefingPreferenceService,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingOrchestratorService",
        FakeDailyBriefingOrchestratorService,
    )

    result = run_due_daily_briefings_job(
        execution_time=datetime(2026, 7, 20, 1, 30, tzinfo=UTC),
        batch_size=1,
        max_batches=5,
    )

    assert isinstance(result, DueDailyBriefingsJobResult)
    assert result.processed_count == 2
    assert result.generated_count == 2
    assert result.failed_count == 0
    assert result.processed_preference_ids == [1, 2]
    assert FakeDailyBriefingPreferenceService.marked_user_ids == [1, 2]
    assert [
        call["notification_channel"]
        for call in FakeDailyBriefingOrchestratorService.calls
    ] == ["push", "email"]
    assert session.closed is True


def test_due_daily_briefings_job_isolates_user_failures(
    monkeypatch,
) -> None:
    session = FakeSession()
    FakeDailyBriefingPreferenceService.marked_user_ids = []
    FakeDailyBriefingOrchestratorService.fail_user_ids = {1}
    monkeypatch.setattr(
        daily_briefing_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingPreferenceService",
        FakeDailyBriefingPreferenceService,
    )
    monkeypatch.setattr(
        daily_briefing_jobs,
        "DailyBriefingOrchestratorService",
        FakeDailyBriefingOrchestratorService,
    )

    result = run_due_daily_briefings_job(
        execution_time=datetime(2026, 7, 20, 1, 30, tzinfo=UTC),
    )

    assert result.processed_count == 2
    assert result.generated_count == 1
    assert result.failed_count == 1
    assert result.failed_preference_ids == [1]
    assert FakeDailyBriefingPreferenceService.marked_user_ids == [2]
    assert session.closed is True
