from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user
from backend.app.core.config import get_settings
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.schemas.auth import AccessTokenRead, AuthenticatedUserRead
from backend.app.services.auth import (
    AuthService,
    AuthenticationError,
)


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/development-token", response_model=AccessTokenRead)
def create_development_token(
    db: Session = Depends(get_db),
) -> AccessTokenRead:
    try:
        token, expires_at = AuthService(
            db=db,
            settings=get_settings(),
        ).issue_development_admin_token()
    except AuthenticationError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error

    return AccessTokenRead(
        access_token=token,
        expires_at=expires_at,
    )


@router.get("/me", response_model=AuthenticatedUserRead)
def get_authenticated_user(
    user: User = Depends(get_current_user),
) -> User:
    return user
