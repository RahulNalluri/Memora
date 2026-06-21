from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal
from backend.app.services.notification_delivery import (
    NotificationDeliveryResult,
    NotificationDeliveryService,
)

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
DeliveryServiceFactory = Callable[..., NotificationDeliveryService]


def deliver_due_notifications_job(
    *,
    session_factory: SessionFactory = SessionLocal,
    delivery_service_factory: DeliveryServiceFactory = NotificationDeliveryService,
    now: datetime | None = None,
    limit: int = 50,
    user_id: int | None = None,
) -> NotificationDeliveryResult:
    db = session_factory()

    try:
        delivery_service = delivery_service_factory(db=db)
        result = delivery_service.deliver_due_notifications(
            now=now,
            limit=limit,
            user_id=user_id,
        )

        logger.info(
            "Notification delivery job completed",
            extra={
                "delivered_count": result.delivered_count,
                "failed_count": result.failed_count,
                "skipped_count": result.skipped_count,
                "total_processed": result.total_processed,
            },
        )

        return result
    except Exception:
        logger.exception("Notification delivery job failed")
        raise
    finally:
        db.close()