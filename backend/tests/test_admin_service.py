import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import User
from backend.app.schemas.admin import AdminUserListQuery
from backend.app.services.admin import (
    AdminAccessDeniedError,
    AdminService,
    AdminUserNotFoundError,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    db = TestingSessionLocal()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def test_get_current_admin_returns_seeded_admin(
    db_session: Session,
) -> None:
    admin = AdminService(db=db_session).get_current_admin()

    assert admin.id == 1
    assert admin.role == "admin"
    assert admin.is_active is True


def test_get_current_admin_rejects_missing_admin(
    db_session: Session,
) -> None:
    with pytest.raises(AdminUserNotFoundError):
        AdminService(db=db_session).get_current_admin(
            admin_user_id=999,
        )


def test_get_current_admin_rejects_non_admin(
    db_session: Session,
) -> None:
    db_session.add(
        User(
            id=2,
            email="user@memora.local",
            display_name="User",
            role="user",
        )
    )
    db_session.commit()

    with pytest.raises(AdminAccessDeniedError):
        AdminService(db=db_session).get_current_admin(
            admin_user_id=2,
        )


def test_list_users_filters_inactive_by_default(
    db_session: Session,
) -> None:
    db_session.add(
        User(
            id=2,
            email="inactive@memora.local",
            display_name="Inactive",
            role="user",
            is_active=False,
        )
    )
    db_session.commit()

    users = AdminService(db=db_session).list_users(
        query=AdminUserListQuery(),
    )

    assert [user.id for user in users] == [1]


def test_list_users_can_include_inactive_and_filter_role(
    db_session: Session,
) -> None:
    db_session.add_all(
        [
            User(
                id=2,
                email="inactive@memora.local",
                display_name="Inactive",
                role="user",
                is_active=False,
            ),
            User(
                id=3,
                email="second-admin@memora.local",
                display_name="Second Admin",
                role="admin",
            ),
        ]
    )
    db_session.commit()

    users = AdminService(db=db_session).list_users(
        query=AdminUserListQuery(
            include_inactive=True,
            role="admin",
        ),
    )

    assert [user.id for user in users] == [1, 3]


def test_get_user_returns_user_for_admin(
    db_session: Session,
) -> None:
    db_session.add(
        User(
            id=2,
            email="user@memora.local",
            display_name="User",
            role="user",
        )
    )
    db_session.commit()

    user = AdminService(db=db_session).get_user(user_id=2)

    assert user.email == "user@memora.local"


def test_get_user_rejects_missing_user(
    db_session: Session,
) -> None:
    with pytest.raises(AdminUserNotFoundError):
        AdminService(db=db_session).get_user(user_id=999)
