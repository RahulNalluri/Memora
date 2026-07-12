import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.dependencies import get_current_admin_user
from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.main import app


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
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


@pytest.fixture()
def client(db_session: Session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db

    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_admin_me_returns_seeded_admin(client: TestClient) -> None:
    response = client.get("/admin/me")

    assert response.status_code == 200
    payload = response.json()

    assert payload["id"] == 1
    assert payload["email"] == "admin@memora.local"
    assert payload["role"] == "admin"
    assert payload["is_active"] is True


def test_admin_me_returns_403_for_non_admin(
    client: TestClient,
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

    app.dependency_overrides[get_current_admin_user] = lambda: (
        db_session.get(User, 2)
    )

    response = client.get("/admin/me")

    assert response.status_code == 403


def test_admin_users_lists_active_users(
    client: TestClient,
    db_session: Session,
) -> None:
    db_session.add_all(
        [
            User(
                id=2,
                email="user@memora.local",
                display_name="User",
                role="user",
            ),
            User(
                id=3,
                email="inactive@memora.local",
                display_name="Inactive",
                role="user",
                is_active=False,
            ),
        ]
    )
    db_session.commit()

    response = client.get("/admin/users")

    assert response.status_code == 200
    payload = response.json()

    assert [user["id"] for user in payload] == [1, 2]


def test_admin_users_can_include_inactive_and_filter_role(
    client: TestClient,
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

    response = client.get(
        "/admin/users?include_inactive=true&role=user"
    )

    assert response.status_code == 200
    payload = response.json()

    assert [user["id"] for user in payload] == [2]


def test_admin_get_user_returns_user(
    client: TestClient,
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

    response = client.get("/admin/users/2")

    assert response.status_code == 200
    assert response.json()["email"] == "user@memora.local"


def test_admin_get_user_returns_404_for_missing_user(
    client: TestClient,
) -> None:
    response = client.get("/admin/users/999")

    assert response.status_code == 404
