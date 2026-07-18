from __future__ import annotations

import sys
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from backend.app.db.base import Base
import backend.app.db.models  # noqa: F401
from backend.app.db.session import engine


def main() -> int:
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={
                "compare_type": True,
                "compare_server_default": True,
            },
        )
        differences = compare_metadata(context, Base.metadata)

    if not differences:
        print("Database schema matches the current SQLAlchemy models.")
        print("It is safe to run: alembic stamp head")
        return 0

    print("Database schema does not match the current models:")
    for difference in differences:
        print(f"- {difference}")

    print("Do not stamp this database until these differences are resolved.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
