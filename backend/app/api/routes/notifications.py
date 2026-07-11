from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.notification import (
    NotificationAction,
    NotificationCreateRequest,
    NotificationRead,
    NotificationUpdateRequest,
)
from backend.app.services.notification import (
    EmptyNotificationMessageError,
    EmptyNotificationTitleError,
    InvalidNotificationChannelError,
    InvalidNotificationPriorityError,
    InvalidNotificationScheduleError,
    InvalidNotificationStatusError,
    InvalidNotificationTypeError,
    NotificationNotFoundError,
    NotificationService,
    NotificationSourceNotFoundError,
)


router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationRead])
def list_notifications(
    status_filter: str | None = Query(default=None, alias="status"),
    notification_type: str | None = None,
    notification_channel: str | None = None,
    priority: str | None = None,
    include_archived: bool = False,
    include_expired: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[NotificationRead]:
    notification_service = NotificationService(db=db)

    try:
        return notification_service.list_notifications(
            status=status_filter,
            notification_type=notification_type,
            notification_channel=notification_channel,
            priority=priority,
            include_archived=include_archived,
            include_expired=include_expired,
            limit=limit,
            user_id=user_id,
        )
    except (
        InvalidNotificationStatusError,
        InvalidNotificationTypeError,
        InvalidNotificationChannelError,
        InvalidNotificationPriorityError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "",
    response_model=NotificationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_notification(
    request: NotificationCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> NotificationRead:
    notification_service = NotificationService(db=db)

    try:
        return notification_service.create_notification(
            title=request.title,
            message=request.message,
            notification_type=request.notification_type,
            notification_channel=request.notification_channel,
            priority=request.priority,
            scheduled_for=request.scheduled_for,
            expires_at=request.expires_at,
            recipient=request.recipient,
            source_message_id=request.source_message_id,
            source_reminder_id=request.source_reminder_id,
            source_task_id=request.source_task_id,
            source_habit_id=request.source_habit_id,
            source_birthday_id=request.source_birthday_id,
            source_memory_id=request.source_memory_id,
            notification_metadata=request.notification_metadata,
            user_id=user_id,
        )
    except (
        EmptyNotificationTitleError,
        EmptyNotificationMessageError,
        InvalidNotificationTypeError,
        InvalidNotificationChannelError,
        InvalidNotificationPriorityError,
        InvalidNotificationScheduleError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except NotificationSourceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.patch("/{notification_id}", response_model=NotificationRead)
def update_notification(
    notification_id: int,
    request: NotificationUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> NotificationRead:
    notification_service = NotificationService(db=db)

    try:
        if request.action == NotificationAction.MARK_PENDING:
            return notification_service.mark_pending(
                notification_id=notification_id,
                user_id=user_id,
            )

        if request.action == NotificationAction.MARK_DELIVERED:
            return notification_service.mark_delivered(
                notification_id=notification_id,
                user_id=user_id,
            )

        if request.action == NotificationAction.MARK_READ:
            return notification_service.mark_read(
                notification_id=notification_id,
                user_id=user_id,
            )

        if request.action == NotificationAction.ARCHIVE:
            return notification_service.archive_notification(
                notification_id=notification_id,
                user_id=user_id,
            )

        if request.action == NotificationAction.MARK_FAILED:
            return notification_service.mark_failed(
                notification_id=notification_id,
                error_message=request.error_message,
                user_id=user_id,
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported notification action: {request.action}",
        )
    except NotificationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
