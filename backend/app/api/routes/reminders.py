from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.reminder import (
    ReminderAction,
    ReminderCreateRequest,
    ReminderRead,
    ReminderUpdateRequest,
)
from backend.app.services.reminder import (
    EmptyReminderTitleError,
    InvalidReminderDateRangeError,
    InvalidReminderDueAtError,
    InvalidReminderPriorityError,
    InvalidReminderStatusError,
    ReminderNotFoundError,
    ReminderService,
    ReminderSourceNotFoundError,
)


router = APIRouter(prefix="/reminders", tags=["reminders"])


@router.get("", response_model=list[ReminderRead])
def list_reminders(
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    due_before: datetime | None = None,
    due_after: datetime | None = None,
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[ReminderRead]:
    reminder_service = ReminderService(db=db)

    try:
        return reminder_service.list_reminders(
            status=status_filter,
            priority=priority,
            due_before=due_before,
            due_after=due_after,
            include_archived=include_archived,
            limit=limit,
            user_id=user_id,
        )
    except (
        InvalidReminderStatusError,
        InvalidReminderPriorityError,
        InvalidReminderDateRangeError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "",
    response_model=ReminderRead,
    status_code=status.HTTP_201_CREATED,
)
def create_reminder(
    request: ReminderCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> ReminderRead:
    reminder_service = ReminderService(db=db)

    try:
        return reminder_service.create_reminder(
            title=request.title,
            note=request.note,
            due_at=request.due_at,
            priority=request.priority,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            reminder_metadata=request.reminder_metadata,
            user_id=user_id,
        )
    except (
        EmptyReminderTitleError,
        InvalidReminderPriorityError,
        InvalidReminderDueAtError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except ReminderSourceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.patch("/{reminder_id}", response_model=ReminderRead)
def update_reminder(
    reminder_id: int,
    request: ReminderUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> ReminderRead:
    reminder_service = ReminderService(db=db)

    try:
        if request.action == ReminderAction.COMPLETE:
            return reminder_service.mark_completed(
                reminder_id=reminder_id,
                user_id=user_id,
            )

        if request.action == ReminderAction.MARK_PENDING:
            return reminder_service.mark_pending(
                reminder_id=reminder_id,
                user_id=user_id,
            )

        if request.action == ReminderAction.ARCHIVE:
            return reminder_service.archive_reminder(
                reminder_id=reminder_id,
                user_id=user_id,
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported reminder action: {request.action}",
        )
    except ReminderNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
