from __future__ import annotations

from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from sqlalchemy import create_engine, inspect

from backend.app.core.database import normalize_database_url
from backend.app.db.base import Base
import backend.app.db.models  # noqa: F401


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    return Config(str(PROJECT_ROOT / "alembic.ini"))


def test_initial_migration_matches_model_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    database_path = tmp_path / "migration.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", database_url)

    command.upgrade(alembic_config(), "head")

    engine = create_engine(database_url)
    try:
        table_names = set(inspect(engine).get_table_names())
        assert table_names == {
            *Base.metadata.tables,
            "alembic_version",
        }

        with engine.connect() as connection:
            migration_context = MigrationContext.configure(connection)
            assert compare_metadata(
                migration_context,
                Base.metadata,
            ) == []
    finally:
        engine.dispose()


def test_initial_migration_compiles_for_postgresql(
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        "ALEMBIC_DATABASE_URL",
        "postgresql+psycopg://memora:password@localhost/memora",
    )
    output = StringIO()
    config = alembic_config()
    config.output_buffer = output

    command.upgrade(config, "head", sql=True)

    sql = output.getvalue()
    assert "CREATE TABLE users" in sql
    assert "CREATE TABLE documents" in sql
    assert "CREATE TABLE notifications" in sql
    assert "SERIAL NOT NULL" in sql


def test_postgresql_urls_use_psycopg_driver() -> None:
    assert normalize_database_url(
        "postgres://user:pass@db/memora"
    ) == "postgresql+psycopg://user:pass@db/memora"
    assert normalize_database_url(
        "postgresql://user:pass@db/memora"
    ) == "postgresql+psycopg://user:pass@db/memora"
    assert normalize_database_url(
        "postgresql+psycopg://user:pass@db/memora"
    ) == "postgresql+psycopg://user:pass@db/memora"
