from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import User


def test_database_tables_can_be_created() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    table_names = set(Base.metadata.tables.keys())

    assert "users" in table_names
    assert "conversations" in table_names
    assert "messages" in table_names
    assert "memories" in table_names
    assert "memory_entities" in table_names
    assert "memory_keywords" in table_names
    assert "tasks" in table_names
    assert "watchlist_items" in table_names


def test_default_admin_user_is_seeded() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = TestingSessionLocal()

    try:
        user = seed_default_user(db)

        assert user.id == 1
        assert user.email == "admin@memora.local"
        assert user.display_name == "Admin"
        assert user.role == "admin"
        assert user.is_active is True
    finally:
        db.close()


def test_default_admin_user_is_not_duplicated() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = TestingSessionLocal()

    try:
        first_user = seed_default_user(db)
        second_user = seed_default_user(db)

        users = db.execute(select(User)).scalars().all()

        assert first_user.id == second_user.id
        assert len(users) == 1
    finally:
        db.close()