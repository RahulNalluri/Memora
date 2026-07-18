# Database migrations

Memora uses Alembic to version its SQLAlchemy schema. SQLite remains the
default local and test database. PostgreSQL is the production target.

## Install database tooling

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-database.txt
```

## Existing local database

Back up `data/memora.db`, verify that it matches the current models, then mark
the existing schema as the initial Alembic revision:

```powershell
.\.venv\Scripts\python.exe scripts\check_database_schema.py
.\.venv\Scripts\python.exe -m alembic stamp head
```

`stamp` records the revision without recreating tables or changing data. Run
it only when the schema check succeeds.

## Fresh database

Set `DATABASE_URL`, then apply every migration:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

For local SQLite, the default URL is `sqlite:///./data/memora.db`. A production
PostgreSQL URL uses the psycopg driver:

```text
postgresql+psycopg://memora:password@localhost:5432/memora
```

## Model changes

After changing models, generate and inspect a migration before applying it:

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "add field"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
```

Never use `Base.metadata.create_all()` to update an application database. That
helper remains available only for isolated tests and smoke scripts.
