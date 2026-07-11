from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.habit import (
    HabitAction,
    HabitCreateRequest,
    HabitRead,
    HabitUpdateRequest,
)
from backend.app.schemas.habit_completion import (
    HabitCompletionCreateRequest,
    HabitCompletionRead,
    HabitCompletionUpdateRequest,
)
from backend.app.schemas.habit_dashboard import HabitDashboardRead
from backend.app.schemas.habit_progress import HabitProgressRead
from backend.app.services.habit import (
    HabitEndedError,
    HabitNotFoundError,
    HabitService,
    HabitSourceNotFoundError,
    InvalidHabitDataError,
    InvalidHabitFrequencyError,
    InvalidHabitScheduleModeError,
    InvalidHabitStateTransitionError,
    InvalidHabitStatusError,
)
from backend.app.services.habit_completion import (
    HabitCompletionNotFoundError,
    HabitCompletionService,
    HabitNotActiveError,
    HabitNotFoundError as CompletionHabitNotFoundError,
    InvalidHabitCompletionActionError,
    InvalidHabitCompletionAmountError,
    InvalidHabitCompletionStatusError,
    InvalidHabitCompletionTransitionError,
    InvalidHabitPeriodDateError,
    InvalidHabitPeriodRangeError,
    InvalidHabitTimezoneError,
)
from backend.app.services.habit_dashboard import (
    HabitDashboardCalculationError,
    HabitDashboardService,
)
from backend.app.services.habit_progress import (
    HabitProgressHabitNotFoundError,
    HabitProgressPeriodLimitError,
    HabitProgressService,
    InvalidHabitProgressTimezoneError,
)

router = APIRouter(prefix="/habits", tags=["habits"])


@router.get("", response_model=list[HabitRead])
def list_habits(
    status_filter: str | None = Query(default=None, alias="status"),
    frequency: str | None = None,
    schedule_mode: str | None = None,
    include_archived: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[HabitRead]:
    service = HabitService(db=db)

    try:
        return service.list_habits(
            status=status_filter,
            frequency=frequency,
            schedule_mode=schedule_mode,
            include_archived=include_archived,
            limit=limit,
            user_id=user_id,
        )
    except (
        InvalidHabitStatusError,
        InvalidHabitFrequencyError,
        InvalidHabitScheduleModeError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "",
    response_model=HabitRead,
    status_code=status.HTTP_201_CREATED,
)
def create_habit(
    request: HabitCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitRead:
    service = HabitService(db=db)

    try:
        return service.create_habit(
            title=request.title,
            description=request.description,
            frequency=request.frequency,
            schedule_mode=request.schedule_mode,
            target_count=request.target_count,
            days_of_week=request.days_of_week,
            day_of_month=request.day_of_month,
            monthly_overflow_policy=request.monthly_overflow_policy,
            start_date=request.start_date,
            end_date=request.end_date,
            timezone=request.timezone,
            reminder_times=request.reminder_times,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            habit_metadata=request.habit_metadata,
            user_id=user_id,
        )
    except InvalidHabitDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except HabitSourceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.get(
    "/dashboard",
    response_model=HabitDashboardRead,
)
def get_habit_dashboard(
    as_of_date: date = Query(...),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitDashboardRead:
    service = HabitDashboardService(db=db)

    try:
        return service.get_dashboard(
            as_of_date=as_of_date,
            user_id=user_id,
        )
    except HabitDashboardCalculationError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get(
    "/{habit_id}/progress",
    response_model=HabitProgressRead,
)
def get_habit_progress(
    habit_id: int,
    as_of_date: date | None = None,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitProgressRead:
    service = HabitProgressService(db=db)

    try:
        return service.calculate_progress(
            habit_id=habit_id,
            as_of_date=as_of_date,
            user_id=user_id,
        )
    except HabitProgressHabitNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidHabitProgressTimezoneError,
        HabitProgressPeriodLimitError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "/{habit_id}/progress/refresh",
    response_model=HabitProgressRead,
)
def refresh_habit_progress(
    habit_id: int,
    as_of_date: date | None = None,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitProgressRead:
    service = HabitProgressService(db=db)

    try:
        return service.refresh_cached_progress(
            habit_id=habit_id,
            as_of_date=as_of_date,
            user_id=user_id,
        )
    except HabitProgressHabitNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidHabitProgressTimezoneError,
        HabitProgressPeriodLimitError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.put(
    "/{habit_id}/completions",
    response_model=HabitCompletionRead,
)
def get_or_create_completion(
    habit_id: int,
    request: HabitCompletionCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitCompletionRead:
    service = HabitCompletionService(db=db)

    try:
        return service.get_or_create_completion(
            habit_id=habit_id,
            period_date=request.period_date,
            initial_count=request.initial_count,
            note=request.note,
            completion_metadata=request.completion_metadata,
            user_id=user_id,
        )
    except CompletionHabitNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except HabitNotActiveError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (
        InvalidHabitCompletionAmountError,
        InvalidHabitPeriodDateError,
        InvalidHabitTimezoneError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get(
    "/{habit_id}/completions",
    response_model=list[HabitCompletionRead],
)
def list_habit_completions(
    habit_id: int,
    status_filter: str | None = Query(default=None, alias="status"),
    period_after: date | None = None,
    period_before: date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[HabitCompletionRead]:
    service = HabitCompletionService(db=db)

    try:
        return service.list_completions(
            habit_id=habit_id,
            status=status_filter,
            period_after=period_after,
            period_before=period_before,
            limit=limit,
            user_id=user_id,
        )
    except CompletionHabitNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidHabitCompletionStatusError,
        InvalidHabitPeriodRangeError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.patch(
    "/{habit_id}/completions/{completion_id}",
    response_model=HabitCompletionRead,
)
def update_habit_completion(
    habit_id: int,
    completion_id: int,
    request: HabitCompletionUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitCompletionRead:
    service = HabitCompletionService(db=db)
    completion = service.get_completion(
        completion_id=completion_id,
        user_id=user_id,
    )

    if completion is None or completion.habit_id != habit_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Habit completion not found: {completion_id}",
        )

    try:
        return service.apply_action(
            completion_id=completion_id,
            action=request.action,
            amount=request.amount,
            note=request.note,
            user_id=user_id,
        )
    except HabitCompletionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidHabitCompletionActionError,
        InvalidHabitCompletionAmountError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except InvalidHabitCompletionTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.get("/{habit_id}", response_model=HabitRead)
def get_habit(
    habit_id: int,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitRead:
    service = HabitService(db=db)
    habit = service.get_habit(
        habit_id=habit_id,
        user_id=user_id,
    )

    if habit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Habit not found: {habit_id}",
        )

    return habit


@router.patch("/{habit_id}", response_model=HabitRead)
def update_habit(
    habit_id: int,
    request: HabitUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> HabitRead:
    service = HabitService(db=db)

    try:
        if request.action == HabitAction.PAUSE:
            return service.pause_habit(
                habit_id=habit_id,
                user_id=user_id,
            )

        if request.action == HabitAction.RESUME:
            return service.resume_habit(
                habit_id=habit_id,
                user_id=user_id,
            )

        if request.action == HabitAction.ARCHIVE:
            return service.archive_habit(
                habit_id=habit_id,
                user_id=user_id,
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported habit action: {request.action}",
        )
    except HabitNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except (
        InvalidHabitStateTransitionError,
        HabitEndedError,
    ) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
