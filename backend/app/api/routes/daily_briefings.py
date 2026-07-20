from __future__ import annotations

from datetime import date, datetime
from typing import NoReturn
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.daily_briefing import (
    DailyBriefingGenerateRequest,
    DailyBriefingRead,
    DailyBriefingRunResponse,
)
from backend.app.schemas.daily_briefing_preference import (
    DailyBriefingPreferenceCreateRequest,
    DailyBriefingPreferenceRead,
    DailyBriefingPreferenceUpdateRequest,
)
from backend.app.services.daily_briefing import (
    DailyBriefingNotFoundError,
    DailyBriefingService,
    InvalidDailyBriefingStatusError,
    InvalidDailyBriefingTransitionError,
)
from backend.app.services.daily_briefing_orchestrator import (
    DailyBriefingOrchestratorService,
)
from backend.app.services.daily_briefing_preference import (
    DailyBriefingPreferenceNotFoundError,
    DailyBriefingPreferenceService,
    DailyBriefingPreferenceServiceError,
    DuplicateDailyBriefingPreferenceError,
    InvalidDailyBriefingEmailAccountError,
    InvalidDailyBriefingPreferenceError,
)

router = APIRouter(
    prefix="/daily-briefings",
    tags=["daily-briefings"],
)


@router.get(
    "",
    response_model=list[DailyBriefingRead],
)
def list_daily_briefings(
    status_filter: str | None = Query(
        default=None,
        alias="status",
    ),
    include_archived: bool = False,
    limit: int = Query(
        default=30,
        ge=1,
        le=100,
    ),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[DailyBriefingRead]:
    service = DailyBriefingService(db=db)

    try:
        return service.list_briefings(
            status=status_filter,
            include_archived=include_archived,
            limit=limit,
            user_id=user_id,
        )
    except InvalidDailyBriefingStatusError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get(
    "/today",
    response_model=DailyBriefingRead,
)
def get_today_daily_briefing(
    briefing_date: date | None = None,
    timezone: str = "Asia/Kolkata",
    generate_if_missing: bool = False,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingRead:
    resolved_date = briefing_date or _today_in_timezone(timezone)
    service = DailyBriefingService(db=db)

    briefing = service.get_by_date(
        briefing_date=resolved_date,
        user_id=user_id,
    )

    if briefing is not None:
        return briefing

    if not generate_if_missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "Daily briefing not found for "
                f"{resolved_date.isoformat()}"
            ),
        )

    orchestrator = DailyBriefingOrchestratorService(db=db)

    try:
        result = orchestrator.generate_daily_briefing(
            briefing_date=resolved_date,
            timezone=timezone,
            user_id=user_id,
            force_regenerate=False,
        )
    except InvalidDailyBriefingTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    return result.briefing


@router.post(
    "/generate",
    response_model=DailyBriefingRunResponse,
)
def generate_daily_briefing(
    request: DailyBriefingGenerateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingRunResponse:
    resolved_date = request.briefing_date or _today_in_timezone(
        request.timezone
    )
    orchestrator = DailyBriefingOrchestratorService(db=db)

    try:
        result = orchestrator.generate_daily_briefing(
            briefing_date=resolved_date,
            timezone=request.timezone,
            user_id=user_id,
            force_regenerate=request.force_regenerate,
        )
    except InvalidDailyBriefingTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    return DailyBriefingRunResponse(
        briefing=DailyBriefingRead.model_validate(result.briefing),
        notification_id=(
            result.notification.id
            if result.notification is not None
            else None
        ),
        created_new_briefing=result.created_new_briefing,
        reused_existing_briefing=result.reused_existing_briefing,
    )


@router.post(
    "/preferences",
    response_model=DailyBriefingPreferenceRead,
    status_code=status.HTTP_201_CREATED,
)
def create_daily_briefing_preference(
    request: DailyBriefingPreferenceCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingPreferenceRead:
    service = DailyBriefingPreferenceService(db=db)

    try:
        preference = service.create_preference(
            **request.model_dump(),
            user_id=user_id,
        )
    except DailyBriefingPreferenceServiceError as error:
        _raise_preference_http_error(error)

    return service.to_read_model(preference)


@router.get(
    "/preferences",
    response_model=DailyBriefingPreferenceRead,
)
def get_daily_briefing_preference(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingPreferenceRead:
    service = DailyBriefingPreferenceService(db=db)
    preference = service.get_preference(user_id=user_id)

    if preference is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "Daily briefing preferences were not found for this user."
            ),
        )

    return service.to_read_model(preference)


@router.patch(
    "/preferences",
    response_model=DailyBriefingPreferenceRead,
)
def update_daily_briefing_preference(
    request: DailyBriefingPreferenceUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingPreferenceRead:
    service = DailyBriefingPreferenceService(db=db)

    try:
        preference = service.update_preference(
            **request.model_dump(exclude_unset=True),
            user_id=user_id,
        )
    except DailyBriefingPreferenceServiceError as error:
        _raise_preference_http_error(error)

    return service.to_read_model(preference)


@router.post(
    "/preferences/pause",
    response_model=DailyBriefingPreferenceRead,
)
def pause_daily_briefing_preference(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingPreferenceRead:
    service = DailyBriefingPreferenceService(db=db)

    try:
        preference = service.pause_preference(user_id=user_id)
    except DailyBriefingPreferenceServiceError as error:
        _raise_preference_http_error(error)

    return service.to_read_model(preference)


@router.post(
    "/preferences/resume",
    response_model=DailyBriefingPreferenceRead,
)
def resume_daily_briefing_preference(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingPreferenceRead:
    service = DailyBriefingPreferenceService(db=db)

    try:
        preference = service.resume_preference(user_id=user_id)
    except DailyBriefingPreferenceServiceError as error:
        _raise_preference_http_error(error)

    return service.to_read_model(preference)


@router.get(
    "/{briefing_id}",
    response_model=DailyBriefingRead,
)
def get_daily_briefing(
    briefing_id: int,
    include_archived: bool = False,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingRead:
    service = DailyBriefingService(db=db)

    briefing = service.get_briefing(
        briefing_id=briefing_id,
        include_archived=include_archived,
        user_id=user_id,
    )

    if briefing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Daily briefing not found: {briefing_id}",
        )

    return briefing


@router.patch(
    "/{briefing_id}/archive",
    response_model=DailyBriefingRead,
)
def archive_daily_briefing(
    briefing_id: int,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> DailyBriefingRead:
    service = DailyBriefingService(db=db)

    try:
        return service.archive_briefing(
            briefing_id=briefing_id,
            user_id=user_id,
        )
    except DailyBriefingNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidDailyBriefingTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


def _raise_preference_http_error(
    error: DailyBriefingPreferenceServiceError,
) -> NoReturn:
    if isinstance(error, DailyBriefingPreferenceNotFoundError):
        status_code = status.HTTP_404_NOT_FOUND
    elif isinstance(error, DuplicateDailyBriefingPreferenceError):
        status_code = status.HTTP_409_CONFLICT
    elif isinstance(
        error,
        (
            InvalidDailyBriefingEmailAccountError,
            InvalidDailyBriefingPreferenceError,
        ),
    ):
        status_code = status.HTTP_400_BAD_REQUEST
    else:
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

    raise HTTPException(
        status_code=status_code,
        detail=str(error),
    ) from error


def _today_in_timezone(
    timezone_name: str,
) -> date:
    try:
        timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown timezone: {timezone_name}",
        ) from error

    return datetime.now(timezone).date()
