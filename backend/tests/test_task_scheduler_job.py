from datetime import UTC, datetime

from backend.app.scheduler.jobs import task_jobs
from backend.app.scheduler.jobs.task_jobs import run_task_notification_job
from backend.app.services.task_notification import TaskNotificationBatchResult


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeTaskNotificationService:
    calls: list[dict] = []

    def __init__(self, db) -> None:
        self.db = db

    def schedule_all_tasks(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs["after_task_id"] is None:
            return TaskNotificationBatchResult(
                processed_task_ids=[1],
                created_notification_ids=[10],
                next_cursor=1,
            )
        return TaskNotificationBatchResult(
            processed_task_ids=[2],
            existing_notification_ids=[11],
            next_cursor=None,
        )


def test_task_notification_job_processes_all_pages(monkeypatch) -> None:
    session = FakeSession()
    FakeTaskNotificationService.calls = []
    monkeypatch.setattr(task_jobs, "SessionLocal", lambda: session)
    monkeypatch.setattr(
        task_jobs,
        "TaskNotificationService",
        FakeTaskNotificationService,
    )

    result = run_task_notification_job(
        batch_size=1,
        execution_time=datetime(2026, 7, 18, tzinfo=UTC),
    )

    assert result.processed_task_ids == [1, 2]
    assert result.created_notification_ids == [10]
    assert result.existing_notification_ids == [11]
    assert result.batches_processed == 2
    assert session.closed is True


def test_scheduler_registers_task_notification_job() -> None:
    from backend.app.scheduler.scheduler import (
        TASK_NOTIFICATION_JOB_ID,
        create_scheduler,
    )

    scheduler = create_scheduler(task_notification_interval_minutes=15)

    try:
        job = scheduler.get_job(TASK_NOTIFICATION_JOB_ID)
        assert job is not None
        assert job.func is run_task_notification_job
        assert job.kwargs["batch_size"] == 100
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
