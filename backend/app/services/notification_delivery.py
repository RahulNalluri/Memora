from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Notification
from backend.app.services.notification import (
    NotificationNotFoundError,
    NotificationService,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_DELIVERY_ATTEMPTS = 3
LOCAL_DELIVERY_CHANNELS = {"in_app", "system"}


@dataclass(slots=True)
class NotificationDeliveryOutcome:
    success: bool
    error_message: str | None = None


class NotificationDeliveryProvider(Protocol):
    def deliver(self, notification: Notification) -> NotificationDeliveryOutcome:
        pass


class LocalNotificationDeliveryProvider:
    def deliver(self, notification: Notification) -> NotificationDeliveryOutcome:
        return NotificationDeliveryOutcome(success=True)


@dataclass(slots=True)
class NotificationDeliveryResult:
    delivered_ids: list[int] = field(default_factory=list)
    failed_ids: list[int] = field(default_factory=list)
    skipped_ids: list[int] = field(default_factory=list)

    @property
    def delivered_count(self) -> int:
        return len(self.delivered_ids)

    @property
    def failed_count(self) -> int:
        return len(self.failed_ids)

    @property
    def skipped_count(self) -> int:
        return len(self.skipped_ids)

    @property
    def total_processed(self) -> int:
        return self.delivered_count + self.failed_count + self.skipped_count


class NotificationDeliveryService:
    def __init__(
        self,
        db: Session,
        notification_service: NotificationService | None = None,
        providers: dict[str, NotificationDeliveryProvider] | None = None,
        max_delivery_attempts: int = DEFAULT_MAX_DELIVERY_ATTEMPTS,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.notification_service = notification_service or NotificationService(db=db)
        self.max_delivery_attempts = max(1, max_delivery_attempts)
        self.providers = providers or self._default_providers()

    def get_due_notifications(
        self,
        *,
        now: datetime | None = None,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[Notification]:
        resolved_user_id = user_id or self.settings.default_user_id
        resolved_now = self._normalize_datetime(now or self._utc_now())
        normalized_limit = self._normalize_limit(limit)

        return (
            self.db.query(Notification)
            .filter(
                Notification.user_id == resolved_user_id,
                Notification.status == "pending",
                or_(
                    Notification.scheduled_for.is_(None),
                    Notification.scheduled_for <= resolved_now,
                ),
                or_(
                    Notification.expires_at.is_(None),
                    Notification.expires_at > resolved_now,
                ),
            )
            .order_by(
                Notification.scheduled_for.asc().nullsfirst(),
                Notification.created_at.asc(),
                Notification.id.asc(),
            )
            .limit(normalized_limit)
            .all()
        )

    def deliver_due_notifications(
        self,
        *,
        now: datetime | None = None,
        limit: int = 50,
        user_id: int | None = None,
    ) -> NotificationDeliveryResult:
        result = NotificationDeliveryResult()

        due_notifications = self.get_due_notifications(
            now=now,
            limit=limit,
            user_id=user_id,
        )

        logger.info("Found %s due notifications", len(due_notifications))

        for notification in due_notifications:
            try:
                delivered_notification = self.deliver_notification(
                    notification_id=notification.id,
                    now=now,
                    user_id=user_id,
                )
            except Exception as error:
                logger.exception(
                    "Unexpected notification delivery failure",
                    extra={"notification_id": notification.id},
                )
                self._mark_failed_after_unexpected_error(
                    notification_id=notification.id,
                    error=error,
                    user_id=user_id,
                )
                result.failed_ids.append(notification.id)
                continue

            if delivered_notification.status == "delivered":
                result.delivered_ids.append(notification.id)
            elif delivered_notification.status == "failed":
                result.failed_ids.append(notification.id)
            else:
                result.skipped_ids.append(notification.id)

        logger.info(
            "Notification delivery completed",
            extra={
                "delivered_count": result.delivered_count,
                "failed_count": result.failed_count,
                "skipped_count": result.skipped_count,
            },
        )

        return result

    def deliver_notification(
        self,
        *,
        notification_id: int,
        now: datetime | None = None,
        user_id: int | None = None,
    ) -> Notification:
        resolved_user_id = user_id or self.settings.default_user_id
        resolved_now = self._normalize_datetime(now or self._utc_now())

        notification = self.notification_service.get_notification(
            notification_id=notification_id,
            user_id=resolved_user_id,
        )

        if notification is None:
            raise NotificationNotFoundError("Notification not found")

        if notification.status != "pending":
            logger.info(
                "Skipping notification because it is not pending",
                extra={
                    "notification_id": notification.id,
                    "status": notification.status,
                },
            )
            return notification

        if notification.scheduled_for is not None and notification.scheduled_for > resolved_now:
            logger.info(
                "Skipping notification because it is scheduled for the future",
                extra={"notification_id": notification.id},
            )
            return notification

        if notification.expires_at is not None and notification.expires_at <= resolved_now:
            return self.notification_service.mark_failed(
                notification_id=notification.id,
                error_message="Notification expired before delivery",
                user_id=resolved_user_id,
            )

        if notification.delivery_attempts >= self.max_delivery_attempts:
            return self.notification_service.mark_failed(
                notification_id=notification.id,
                error_message="Notification exceeded maximum delivery attempts",
                user_id=resolved_user_id,
            )

        provider = self.providers.get(notification.notification_channel)

        if provider is None:
            return self.notification_service.mark_failed(
                notification_id=notification.id,
                error_message=(
                    "Delivery channel is not configured: "
                    f"{notification.notification_channel}"
                ),
                user_id=resolved_user_id,
            )

        outcome = provider.deliver(notification)

        if not outcome.success:
            return self.notification_service.mark_failed(
                notification_id=notification.id,
                error_message=outcome.error_message or "Notification delivery failed",
                user_id=resolved_user_id,
            )

        return self.notification_service.mark_delivered(
            notification_id=notification.id,
            user_id=resolved_user_id,
        )

    def _mark_failed_after_unexpected_error(
        self,
        *,
        notification_id: int,
        error: Exception,
        user_id: int | None,
    ) -> None:
        try:
            self.notification_service.mark_failed(
                notification_id=notification_id,
                error_message=f"Unexpected delivery error: {type(error).__name__}",
                user_id=user_id or self.settings.default_user_id,
            )
        except Exception:
            logger.exception(
                "Failed to mark notification as failed after delivery exception",
                extra={"notification_id": notification_id},
            )

    def _default_providers(self) -> dict[str, NotificationDeliveryProvider]:
        local_provider = LocalNotificationDeliveryProvider()

        return {
            channel: local_provider
            for channel in LOCAL_DELIVERY_CHANNELS
        }

    def _normalize_limit(self, limit: int) -> int:
        if limit < 1:
            return 1
        if limit > 100:
            return 100
        return limit

    def _normalize_datetime(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value

        return value.astimezone(UTC).replace(tzinfo=None)

    def _utc_now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)