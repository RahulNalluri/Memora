from datetime import UTC, date, datetime

import pytest

from backend.app.scheduler.jobs import daily_briefing_jobs
from backend.app.scheduler.jobs.daily_briefing_jobs import (
    DailyBriefingJobResult,
    run_daily_briefing_job,
)


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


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

    def __init__(self, db) -> None:
        self.db = db

    def generate_daily_briefing(self, **kwargs):
        self.__class__.calls.append(kwargs)

        if self.__class__.should_raise:
            raise RuntimeError("daily briefing failure")

        return FakeRunResult()


@pytest.fixture(autouse=True)
def reset_fake_service() -> None:
    FakeDailyBriefingOrchestratorService.calls = []
    FakeDailyBriefingOrchestratorService.should_raise = False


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
        daily_briefing_hour_utc=1,
        daily_briefing_minute_utc=30,
    )

    try:
        job = scheduler.get_job(DAILY_BRIEFING_JOB_ID)

        assert job is not None
        assert job.id == DAILY_BRIEFING_JOB_ID
        assert job.func is run_daily_briefing_job
        assert job.kwargs == {
            "timezone": "Asia/Kolkata",
        }
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)