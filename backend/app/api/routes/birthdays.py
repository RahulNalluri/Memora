from datetime import date

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.birthday import (
    BirthdayAction,
    BirthdayCreateRequest,
    BirthdayEditRequest,
    BirthdayRead,
    BirthdayUpcomingRead,
    BirthdayUpdateRequest,
)
from backend.app.services.birthday import (
    BirthdayNotFoundError,
    BirthdayService,
    BirthdaySourceNotFoundError,
    DuplicateBirthdayError,
    InvalidBirthdayDataError,
    InvalidBirthdayStatusError,
)


router = APIRouter(
    prefix="/birthdays",
    tags=["birthdays"],
)


@router.get(
    "",
    response_model=list[BirthdayRead],
)
def list_birthdays(
    status_filter: str | None = Query(
        default=None,
        alias="status",
    ),
    relationship: str | None = None,
    include_archived: bool = False,
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[BirthdayRead]:
    service = BirthdayService(db=db)

    try:
        return service.list_birthdays(
            status=status_filter,
            relationship=relationship,
            include_archived=include_archived,
            limit=limit,
            user_id=user_id,
        )
    except InvalidBirthdayStatusError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "",
    response_model=BirthdayRead,
    status_code=status.HTTP_201_CREATED,
)
def create_birthday(
    request: BirthdayCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> BirthdayRead:
    service = BirthdayService(db=db)

    try:
        return service.create_birthday(
            name=request.name,
            birth_month=request.birth_month,
            birth_day=request.birth_day,
            birth_year=request.birth_year,
            relationship=request.relationship,
            email=request.email,
            phone=request.phone,
            notes=request.notes,
            timezone=request.timezone,
            reminder_days_before=(
                request.reminder_days_before
            ),
            reminder_time=request.reminder_time,
            leap_day_policy=request.leap_day_policy,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            birthday_metadata=request.birthday_metadata,
            user_id=user_id,
        )
    except InvalidBirthdayDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except BirthdaySourceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except DuplicateBirthdayError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error


@router.get(
    "/upcoming",
    response_model=list[BirthdayUpcomingRead],
)
def list_upcoming_birthdays(
    as_of_date: date = Query(...),
    upcoming_days: int = Query(
        default=365,
        ge=0,
        le=366,
    ),
    relationship: str | None = None,
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[BirthdayUpcomingRead]:
    service = BirthdayService(db=db)

    try:
        return service.list_upcoming_birthdays(
            as_of_date=as_of_date,
            upcoming_days=upcoming_days,
            relationship=relationship,
            limit=limit,
            user_id=user_id,
        )
    except InvalidBirthdayDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get(
    "/{birthday_id}",
    response_model=BirthdayRead,
)
def get_birthday(
    birthday_id: int,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> BirthdayRead:
    service = BirthdayService(db=db)
    birthday = service.get_birthday(
        birthday_id=birthday_id,
        user_id=user_id,
    )

    if birthday is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Birthday not found: {birthday_id}",
        )

    return birthday


@router.patch(
    "/{birthday_id}",
    response_model=BirthdayRead,
)
def edit_birthday(
    birthday_id: int,
    request: BirthdayEditRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> BirthdayRead:
    service = BirthdayService(db=db)

    try:
        return service.update_birthday(
            birthday_id=birthday_id,
            request=request,
            user_id=user_id,
        )
    except BirthdayNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except DuplicateBirthdayError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except InvalidBirthdayDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.patch(
    "/{birthday_id}/state",
    response_model=BirthdayRead,
)
def update_birthday_state(
    birthday_id: int,
    request: BirthdayUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> BirthdayRead:
    service = BirthdayService(db=db)

    try:
        if request.action == BirthdayAction.ARCHIVE:
            return service.archive_birthday(
                birthday_id=birthday_id,
                user_id=user_id,
            )

        if request.action == BirthdayAction.RESTORE:
            return service.restore_birthday(
                birthday_id=birthday_id,
                user_id=user_id,
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported birthday action: "
                f"{request.action}"
            ),
        )
    except BirthdayNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
