from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Notification, Task
from backend.app.services.task import TaskService
from backend.app.services.task_notification import (
    TaskNotificationService,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    seed_default_user(session)

    try:
        yield session
    finally:
        session.close()


def create_task(db_session, *, due_date: datetime, title: str = "Submit project"):
    task = Task(
        user_id=1,
        title=title,
        status="pending",
        priority="high",
        due_date=due_date.replace(tzinfo=None),
        task_metadata={},
    )
    db_session.add(task)
    db_session.commit()
    db_session.refresh(task)
    return task


def test_schedules_notification_one_day_before_deadline(db_session) -> None:
    execution_time = datetime(2026, 7, 18, 10, 0, tzinfo=UTC)
    due_at = datetime(2026, 7, 21, 18, 0, tzinfo=UTC)
    task = create_task(db_session, due_date=due_at)
    service = TaskNotificationService(db=db_session)

    result = service.schedule_deadline_notification(
        task_id=task.id,
        execution_time=execution_time,
        user_id=1,
    )

    notification = db_session.get(Notification, result.created_notification_ids[0])
    assert notification.scheduled_for == datetime(2026, 7, 20, 18, 0)
    assert notification.expires_at == due_at.replace(tzinfo=None)
    assert notification.source_task_id == task.id
    assert notification.notification_type == "task"
    assert notification.priority == "high"


def test_repeated_scheduling_does_not_create_duplicates(db_session) -> None:
    execution_time = datetime(2026, 7, 18, 10, 0, tzinfo=UTC)
    task = create_task(
        db_session,
        due_date=datetime(2026, 7, 21, 18, 0, tzinfo=UTC),
    )
    service = TaskNotificationService(db=db_session)

    first = service.schedule_deadline_notification(
        task_id=task.id,
        execution_time=execution_time,
    )
    second = service.schedule_deadline_notification(
        task_id=task.id,
        execution_time=execution_time,
    )

    assert len(first.created_notification_ids) == 1
    assert second.created_notification_ids == []
    assert second.existing_notification_ids == first.created_notification_ids
    assert db_session.query(Notification).count() == 1


def test_short_notice_task_schedules_notification_immediately(db_session) -> None:
    execution_time = datetime(2026, 7, 18, 10, 0, tzinfo=UTC)
    task = create_task(
        db_session,
        due_date=execution_time + timedelta(hours=6),
    )
    service = TaskNotificationService(db=db_session)

    result = service.schedule_deadline_notification(
        task_id=task.id,
        execution_time=execution_time,
    )

    notification = db_session.get(Notification, result.created_notification_ids[0])
    assert notification.scheduled_for == execution_time.replace(tzinfo=None)


def test_completed_task_archives_pending_deadline_notification(db_session) -> None:
    due_at = datetime.now(UTC) + timedelta(days=3)
    task_service = TaskService(db=db_session)
    task = task_service.create_task(
        title="Submit project",
        due_date=due_at,
    )
    notification = (
        db_session.query(Notification)
        .filter(Notification.source_task_id == task.id)
        .one()
    )

    task_service.mark_completed(task_id=task.id)
    db_session.refresh(notification)

    assert notification.status == "archived"
    assert notification.archived_at is not None


def test_batch_supports_cursor_pagination(db_session) -> None:
    due_at = datetime(2026, 7, 25, 12, 0, tzinfo=UTC)
    first = create_task(db_session, due_date=due_at, title="First")
    second = create_task(db_session, due_date=due_at, title="Second")
    service = TaskNotificationService(db=db_session)

    first_batch = service.schedule_all_tasks(
        execution_time=datetime(2026, 7, 18, tzinfo=UTC),
        limit=1,
    )
    second_batch = service.schedule_all_tasks(
        execution_time=datetime(2026, 7, 18, tzinfo=UTC),
        limit=1,
        after_task_id=first_batch.next_cursor,
    )

    assert first_batch.processed_task_ids == [first.id]
    assert first_batch.next_cursor == first.id
    assert second_batch.processed_task_ids == [second.id]

