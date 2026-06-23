from datetime import UTC, datetime

import pytest

from backend.app.scheduler.jobs.habit_jobs import (
    run_habit_maintenance_job,
)
from backend.app.services.habit_maintenance import (
    HabitMaintenanceResult,
)


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class PaginatedMaintenanceService:
    def __init__(self, db) -> None:
        self.db = db
        self.calls = []

    def process_active_habits(
        self,
        *,
        execution_time=None,
        user_id=None,
        after_habit_id=None,
        limit=100,
    ) -> HabitMaintenanceResult:
        self.calls.append(
            {
                "execution_time": execution_time,
                "user_id": user_id,
                "after_habit_id": after_habit_id,
                "limit": limit,
            }
        )

        if after_habit_id is None:
            return HabitMaintenanceResult(
                processed_habit_ids=[1, 2],
                created_completion_ids=[10, 11],
                marked_missed_ids=[10],
                refreshed_habit_ids=[1, 2],
                next_cursor=2,
            )

        return HabitMaintenanceResult(
            processed_habit_ids=[3],
            created_completion_ids=[12],
            refreshed_habit_ids=[3],
            next_cursor=None,
        )


class CrashingMaintenanceService:
    def __init__(self, db) -> None:
        self.db = db

    def process_active_habits(self, **kwargs):
        raise RuntimeError("maintenance failed")


class EndlessMaintenanceService:
    def __init__(self, db) -> None:
        self.db = db

    def process_active_habits(
        self,
        *,
        after_habit_id=None,
        **kwargs,
    ) -> HabitMaintenanceResult:
        next_cursor = (after_habit_id or 0) + 1

        return HabitMaintenanceResult(
            processed_habit_ids=[next_cursor],
            next_cursor=next_cursor,
        )


def test_habit_maintenance_job_processes_all_pages() -> None:
    fake_session = FakeSession()
    created_services = []
    execution_time = datetime(
        2026,
        6,
        23,
        0,
        0,
        tzinfo=UTC,
    )

    def session_factory():
        return fake_session

    def maintenance_service_factory(db):
        service = PaginatedMaintenanceService(db=db)
        created_services.append(service)
        return service

    result = run_habit_maintenance_job(
        session_factory=session_factory,
        maintenance_service_factory=(
            maintenance_service_factory
        ),
        execution_time=execution_time,
        user_id=1,
        batch_size=2,
    )

    service = created_services[0]

    assert result.processed_habit_ids == [1, 2, 3]
    assert result.created_completion_ids == [10, 11, 12]
    assert result.marked_missed_ids == [10]
    assert result.refreshed_habit_ids == [1, 2, 3]
    assert result.next_cursor is None

    assert len(service.calls) == 2
    assert service.calls[0]["after_habit_id"] is None
    assert service.calls[1]["after_habit_id"] == 2
    assert service.calls[0]["limit"] == 2
    assert fake_session.closed is True


def test_habit_maintenance_job_stops_at_batch_limit() -> None:
    fake_session = FakeSession()

    def session_factory():
        return fake_session

    result = run_habit_maintenance_job(
        session_factory=session_factory,
        maintenance_service_factory=(
            EndlessMaintenanceService
        ),
        max_batches=2,
    )

    assert result.processed_habit_ids == [1, 2]
    assert result.next_cursor == 2
    assert fake_session.closed is True


def test_habit_maintenance_job_closes_session_on_error() -> None:
    fake_session = FakeSession()

    def session_factory():
        return fake_session

    with pytest.raises(
        RuntimeError,
        match="maintenance failed",
    ):
        run_habit_maintenance_job(
            session_factory=session_factory,
            maintenance_service_factory=(
                CrashingMaintenanceService
            ),
        )

    assert fake_session.closed is True
    
    
    
def test_scheduler_registers_habit_maintenance_job() -> None:
    from backend.app.scheduler.scheduler import (
        HABIT_MAINTENANCE_JOB_ID,
        create_scheduler,
    )

    scheduler = create_scheduler(
        habit_maintenance_interval_minutes=15,
        habit_maintenance_batch_size=25,
        habit_maintenance_max_batches=10,
    )

    job = scheduler.get_job(HABIT_MAINTENANCE_JOB_ID)

    assert job is not None
    assert job.id == HABIT_MAINTENANCE_JOB_ID
    assert job.name == "run_habit_maintenance_job"
    assert job.kwargs == {
        "batch_size": 25,
        "max_batches": 10,
    }
    assert job.max_instances == 1