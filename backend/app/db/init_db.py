from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.base import Base
from backend.app.db.models import User
from backend.app.db.session import engine


def create_db_and_tables() -> None:
    """Create tables for isolated tests and local smoke scripts.

    Application databases must use ``alembic upgrade head`` so schema
    changes are tracked and repeatable.
    """
    Base.metadata.create_all(bind=engine)


def seed_default_user(db: Session) -> User:
    settings = get_settings()
    user = db.get(User, settings.default_user_id)

    if user is not None:
        return user

    user = User(
        id=settings.default_user_id,
        email="admin@memora.local",
        display_name="Admin",
        role="admin",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
