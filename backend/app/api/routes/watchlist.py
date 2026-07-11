from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user_id
from backend.app.db.session import get_db
from backend.app.schemas.watchlist import (
    WatchlistAction,
    WatchlistItemRead,
    WatchlistUpdateRequest,
)
from backend.app.services.watchlist import (
    InvalidWatchlistItemTypeError,
    InvalidWatchlistStatusError,
    WatchlistItemNotFoundError,
    WatchlistService,
)


router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.get("", response_model=list[WatchlistItemRead])
def list_watchlist_items(
    status_filter: str | None = Query(default=None, alias="status"),
    item_type: str | None = None,
    include_archived: bool = False,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[WatchlistItemRead]:
    watchlist_service = WatchlistService(db=db)

    try:
        return watchlist_service.list_items(
            status=status_filter,
            item_type=item_type,
            include_archived=include_archived,
            user_id=user_id,
        )
    except (InvalidWatchlistStatusError, InvalidWatchlistItemTypeError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.patch("/{item_id}", response_model=WatchlistItemRead)
def update_watchlist_item(
    item_id: int,
    request: WatchlistUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> WatchlistItemRead:
    watchlist_service = WatchlistService(db=db)

    try:
        if request.action == WatchlistAction.COMPLETE:
            return watchlist_service.mark_completed(
                item_id=item_id,
                user_id=user_id,
            )

        if request.action == WatchlistAction.MARK_PENDING:
            return watchlist_service.mark_pending(
                item_id=item_id,
                user_id=user_id,
            )

        if request.action == WatchlistAction.ARCHIVE:
            return watchlist_service.archive_item(
                item_id=item_id,
                user_id=user_id,
            )

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported watchlist action: {request.action}",
        )
    except WatchlistItemNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
