from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_admin_user, get_db
from backend.app.db.models import User
from backend.app.schemas.admin import AdminUserListQuery, AdminUserRead
from backend.app.services.admin import (
    AdminAccessDeniedError,
    AdminService,
    AdminUserNotFoundError,
)


router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/me", response_model=AdminUserRead)
def get_current_admin(
    admin_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
) -> AdminUserRead:
    service = AdminService(db=db)

    try:
        return service.get_current_admin(admin_user_id=admin_user.id)
    except AdminUserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except AdminAccessDeniedError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error


@router.get("/users", response_model=list[AdminUserRead])
def list_users(
    include_inactive: bool = False,
    role: str | None = Query(default=None, max_length=50),
    limit: int = Query(default=50, ge=1, le=100),
    admin_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
) -> list[AdminUserRead]:
    service = AdminService(db=db)

    try:
        return service.list_users(
            query=AdminUserListQuery(
                include_inactive=include_inactive,
                role=role,
                limit=limit,
            ),
            admin_user_id=admin_user.id,
        )
    except AdminUserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except AdminAccessDeniedError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error


@router.get("/users/{user_id}", response_model=AdminUserRead)
def get_user(
    user_id: int,
    admin_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
) -> AdminUserRead:
    service = AdminService(db=db)

    try:
        return service.get_user(
            user_id=user_id,
            admin_user_id=admin_user.id,
        )
    except AdminUserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except AdminAccessDeniedError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
