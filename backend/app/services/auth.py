from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.security import JWTService
from backend.app.db.models import User


class AuthenticationError(Exception):
    pass


class AuthenticatedUserNotFoundError(AuthenticationError):
    pass


class InactiveUserError(AuthenticationError):
    pass


class DevelopmentTokenDisabledError(AuthenticationError):
    pass


class AuthService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.jwt_service = JWTService(settings=settings)

    def get_active_user(self, *, user_id: int) -> User:
        user = self.db.get(User, user_id)
        if user is None:
            raise AuthenticatedUserNotFoundError(
                f"Authenticated user not found: {user_id}"
            )
        if not user.is_active:
            raise InactiveUserError("Authenticated user is inactive.")
        return user

    def issue_development_admin_token(self) -> tuple[str, datetime]:
        if self.settings.environment.strip().lower() not in {
            "development",
            "test",
        }:
            raise DevelopmentTokenDisabledError(
                "Development token issuance is disabled."
            )

        user = self.get_active_user(
            user_id=self.settings.default_user_id
        )
        if user.role != "admin":
            raise DevelopmentTokenDisabledError(
                "The default development user is not an admin."
            )
        return self.jwt_service.create_access_token(
            user_id=user.id,
            role=user.role,
        )
