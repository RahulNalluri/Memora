import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.config import Settings
from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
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
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    seed_default_user(db)
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(db_session: Session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_development_token_authenticates_admin(
    client: TestClient,
) -> None:
    token_response = client.post("/auth/development-token")

    assert token_response.status_code == 200
    token_payload = token_response.json()
    assert token_payload["token_type"] == "bearer"
    assert token_payload["access_token"]

    me_response = client.get(
        "/auth/me",
        headers={
            "Authorization": (
                f"Bearer {token_payload['access_token']}"
            )
        },
    )

    assert me_response.status_code == 200
    assert me_response.json() == {
        "id": 1,
        "email": "admin@memora.local",
        "display_name": "Admin",
        "role": "admin",
        "is_active": True,
    }


def test_auth_me_rejects_invalid_bearer_token(
    client: TestClient,
) -> None:
    response = client.get(
        "/auth/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_auth_me_supports_phase_one_fallback(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        auth_required=False,
        jwt_secret_key=(
            "a-secure-test-secret-with-at-least-32-characters"
        ),
        _env_file=None,
    )
    monkeypatch.setattr(
        "backend.app.api.dependencies.get_settings",
        lambda: settings,
    )

    response = client.get("/auth/me")

    assert response.status_code == 200
    assert response.json()["id"] == 1


def test_auth_me_requires_token_when_auth_is_enabled(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        auth_required=True,
        jwt_secret_key=(
            "a-secure-test-secret-with-at-least-32-characters"
        ),
        _env_file=None,
    )
    monkeypatch.setattr(
        "backend.app.api.dependencies.get_settings",
        lambda: settings,
    )

    response = client.get("/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication is required."
    assert response.headers["www-authenticate"] == "Bearer"
