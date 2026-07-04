from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import User
from backend.app.schemas.admin import AdminUserListQuery


class AdminServiceError(Exception):
    pass


class AdminUserNotFoundError(AdminServiceError):
    pass


class AdminAccessDeniedError(AdminServiceError):
    pass


class AdminService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def get_current_admin(
        self,
        *,
        admin_user_id: int | None = None,
    ) -> User:
        resolved_admin_user_id = (
            admin_user_id or self.settings.default_user_id
        )
        user = self.db.get(User, resolved_admin_user_id)

        if user is None:
            raise AdminUserNotFoundError(
                f"Admin user not found: {resolved_admin_user_id}"
            )

        if not user.is_active:
            raise AdminAccessDeniedError("Admin user is inactive.")

        if user.role != "admin":
            raise AdminAccessDeniedError(
                "Current user does not have admin access."
            )

        return user

    def list_users(
        self,
        *,
        query: AdminUserListQuery,
        admin_user_id: int | None = None,
    ) -> list[User]:
        self.get_current_admin(admin_user_id=admin_user_id)

        db_query = self.db.query(User)

        if not query.include_inactive:
            db_query = db_query.filter(User.is_active.is_(True))

        if query.role is not None:
            db_query = db_query.filter(User.role == query.role)

        return (
            db_query.order_by(User.id.asc())
            .limit(query.limit)
            .all()
        )

    def get_user(
        self,
        *,
        user_id: int,
        admin_user_id: int | None = None,
    ) -> User:
        self.get_current_admin(admin_user_id=admin_user_id)

        user = self.db.get(User, user_id)

        if user is None:
            raise AdminUserNotFoundError(f"User not found: {user_id}")

        return user
