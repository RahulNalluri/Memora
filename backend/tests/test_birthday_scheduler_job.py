from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from backend.app.scheduler.jobs import birthday_jobs
from backend.app.scheduler.jobs.birthday_jobs import (
    BirthdayNotificationJobResult,
    run_birthday_notification_job,
)
from backend.app.services.birthday_notification import (
    BirthdayNotificationBatchResult,
)


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeBirthdayNotificationService:
    batches: list[BirthdayNotificationBatchResult] = []
    calls: list[dict] = []
    should_raise: bool = False

    def __init__(self, db) -> None:
        self.db = db

    def schedule_all_birthdays(self, **kwargs):
        self.__class__.calls.append(kwargs)

        if self.__class__.should_raise:
            raise RuntimeError("scheduler failure")

        if not self.__class__.batches:
            return BirthdayNotificationBatchResult()

        return self.__class__.batches.pop(0)


@pytest.fixture(autouse=True)
def reset_fake_service() -> None:
    FakeBirthdayNotificationService.batches = []
    FakeBirthdayNotificationService.calls = []
    FakeBirthdayNotificationService.should_raise = False


def test_birthday_notification_job_processes_all_pages(
    monkeypatch,
) -> None:
    session = FakeSession()

    monkeypatch.setattr(
        birthday_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        birthday_jobs,
        "BirthdayNotificationService",
        FakeBirthdayNotificationService,
    )

    FakeBirthdayNotificationService.batches = [
        BirthdayNotificationBatchResult(
            processed_birthday_ids=[1, 2],
            created_notification_ids=[10, 11],
            existing_notification_ids=[20],
            failed_birthday_ids=[],
            next_cursor=2,
        ),
        BirthdayNotificationBatchResult(
            processed_birthday_ids=[3],
            created_notification_ids=[12],
            archived_notification_ids=[30],
            failed_birthday_ids=[4],
            next_cursor=None,
        ),
    ]

    result = run_birthday_notification_job(
        batch_size=2,
        max_batches=5,
        execution_time=datetime(2026, 7, 1, tzinfo=UTC),
        user_id=1,
    )

    assert isinstance(result, BirthdayNotificationJobResult)
    assert result.processed_birthday_ids == [1, 2, 3]
    assert result.created_notification_ids == [10, 11, 12]
    assert result.existing_notification_ids == [20]
    assert result.archived_notification_ids == [30]
    assert result.failed_birthday_ids == [4]
    assert result.batches_processed == 2
    assert result.stopped_at_cursor is None
    assert session.closed is True

    assert FakeBirthdayNotificationService.calls[0]["after_birthday_id"] is None
    assert FakeBirthdayNotificationService.calls[1]["after_birthday_id"] == 2


def test_birthday_notification_job_stops_at_batch_limit(
    monkeypatch,
) -> None:
    session = FakeSession()

    monkeypatch.setattr(
        birthday_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        birthday_jobs,
        "BirthdayNotificationService",
        FakeBirthdayNotificationService,
    )

    FakeBirthdayNotificationService.batches = [
        BirthdayNotificationBatchResult(
            processed_birthday_ids=[1],
            created_notification_ids=[10],
            next_cursor=1,
        ),
        BirthdayNotificationBatchResult(
            processed_birthday_ids=[2],
            created_notification_ids=[11],
            next_cursor=2,
        ),
    ]

    result = run_birthday_notification_job(
        batch_size=1,
        max_batches=1,
        execution_time=datetime(2026, 7, 1, tzinfo=UTC),
    )

    assert result.processed_birthday_ids == [1]
    assert result.created_notification_ids == [10]
    assert result.batches_processed == 1
    assert result.stopped_at_cursor == 1
    assert len(FakeBirthdayNotificationService.calls) == 1
    assert session.closed is True


def test_birthday_notification_job_closes_session_on_error(
    monkeypatch,
) -> None:
    session = FakeSession()

    monkeypatch.setattr(
        birthday_jobs,
        "SessionLocal",
        lambda: session,
    )
    monkeypatch.setattr(
        birthday_jobs,
        "BirthdayNotificationService",
        FakeBirthdayNotificationService,
    )

    FakeBirthdayNotificationService.should_raise = True

    with pytest.raises(RuntimeError, match="scheduler failure"):
        run_birthday_notification_job(
            execution_time=datetime(2026, 7, 1, tzinfo=UTC),
        )

    assert session.closed is True


def test_scheduler_registers_birthday_notification_job() -> None:
    from backend.app.scheduler.scheduler import (
        BIRTHDAY_NOTIFICATION_JOB_ID,
        create_scheduler,
    )

    scheduler = create_scheduler(
        notification_delivery_interval_seconds=60,
        habit_maintenance_interval_minutes=60,
        birthday_notification_interval_minutes=60,
    )

    try:
        job = scheduler.get_job(BIRTHDAY_NOTIFICATION_JOB_ID)

        assert job is not None
        assert job.id == BIRTHDAY_NOTIFICATION_JOB_ID
        assert job.func is run_birthday_notification_job
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)