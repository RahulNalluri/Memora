from datetime import datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.admin import AdminUserListQuery, AdminUserRead


def test_admin_user_read_normalizes_text() -> None:
    user = AdminUserRead(
        id=1,
        email=" ADMIN@MEMORA.LOCAL ",
        display_name=" Admin  User ",
        role=" admin ",
        is_active=True,
        created_at=datetime(2026, 7, 3, 10, 0, 0),
        updated_at=datetime(2026, 7, 3, 10, 0, 0),
    )

    assert user.email == "admin@memora.local"
    assert user.display_name == "Admin User"
    assert user.role == "admin"


def test_admin_user_list_query_defaults() -> None:
    query = AdminUserListQuery()

    assert query.include_inactive is False
    assert query.role is None
    assert query.limit == 50


def test_admin_user_list_query_normalizes_role() -> None:
    query = AdminUserListQuery(role=" ADMIN ", limit=10)

    assert query.role == "admin"
    assert query.limit == 10


def test_admin_user_list_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        AdminUserListQuery(limit=0)
