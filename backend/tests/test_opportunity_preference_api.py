import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.dependencies import get_current_user_id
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
    factory = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = factory()
    seed_default_user(db)
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> TestClient:
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = lambda: 1
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_get_returns_not_found_before_setup(client: TestClient) -> None:
    response = client.get("/opportunity-preferences")
    assert response.status_code == 404


def test_put_creates_and_updates_preference(client: TestClient) -> None:
    payload = {
        "age_group": "21_24",
        "career_stage": "student",
        "interests": ["internships", "hackathons"],
        "preferred_locations": ["Hyderabad"],
        "work_mode": "hybrid",
        "enabled": True,
    }
    created = client.put("/opportunity-preferences", json=payload)
    updated = client.put(
        "/opportunity-preferences",
        json={**payload, "work_mode": "remote"},
    )

    assert created.status_code == 200
    assert created.json()["user_id"] == 1
    assert created.json()["interests"] == ["internships", "hackathons"]
    assert updated.status_code == 200
    assert updated.json()["id"] == created.json()["id"]
    assert updated.json()["work_mode"] == "remote"


def test_delete_resets_preference(client: TestClient) -> None:
    client.put("/opportunity-preferences", json={})

    response = client.delete("/opportunity-preferences")

    assert response.status_code == 204
    assert client.get("/opportunity-preferences").status_code == 404
