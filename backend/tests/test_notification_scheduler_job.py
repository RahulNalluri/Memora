from __future__ import annotations

from datetime import datetime

import pytest

from backend.app.scheduler.jobs.notification_jobs import deliver_due_notifications_job
from backend.app.scheduler.scheduler import (
    NOTIFICATION_DELIVERY_JOB_ID,
    create_scheduler,
)
from backend.app.services.notification_delivery import NotificationDeliveryResult


class FakeSession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeNotificationDeliveryService:
    def __init__(self, db, result: NotificationDeliveryResult | None = None) -> None:
        self.db = db
        self.result = result or NotificationDeliveryResult(delivered_ids=[1, 2])
        self.called_with = None

    def deliver_due_notifications(
        self,
        *,
        now=None,
        limit=50,
        user_id=None,
    ) -> NotificationDeliveryResult:
        self.called_with = {
            "now": now,
            "limit": limit,
            "user_id": user_id,
        }
        return self.result


class CrashingNotificationDeliveryService:
    def __init__(self, db) -> None:
        self.db = db

    def deliver_due_notifications(
        self,
        *,
        now=None,
        limit=50,
        user_id=None,
    ) -> NotificationDeliveryResult:
        raise RuntimeError("delivery failed")


def test_deliver_due_notifications_job_calls_delivery_service() -> None:
    fake_session = FakeSession()
    created_services = []
    now = datetime(2026, 6, 21, 7, 0, 0)

    def session_factory():
        return fake_session

    def delivery_service_factory(db):
        service = FakeNotificationDeliveryService(db=db)
        created_services.append(service)
        return service

    result = deliver_due_notifications_job(
        session_factory=session_factory,
        delivery_service_factory=delivery_service_factory,
        now=now,
        limit=25,
        user_id=1,
    )

    assert result.delivered_ids == [1, 2]
    assert len(created_services) == 1
    assert created_services[0].db is fake_session
    assert created_services[0].called_with == {
        "now": now,
        "limit": 25,
        "user_id": 1,
    }
    assert fake_session.closed is True


def test_deliver_due_notifications_job_closes_session_on_error() -> None:
    fake_session = FakeSession()

    def session_factory():
        return fake_session

    def delivery_service_factory(db):
        return CrashingNotificationDeliveryService(db=db)

    with pytest.raises(RuntimeError, match="delivery failed"):
        deliver_due_notifications_job(
            session_factory=session_factory,
            delivery_service_factory=delivery_service_factory,
        )

    assert fake_session.closed is True


def test_create_scheduler_registers_notification_delivery_job() -> None:
    scheduler = create_scheduler(notification_delivery_interval_seconds=10)

    job = scheduler.get_job(NOTIFICATION_DELIVERY_JOB_ID)

    assert job is not None
    assert job.id == NOTIFICATION_DELIVERY_JOB_ID
    assert job.name == "deliver_due_notifications_job"