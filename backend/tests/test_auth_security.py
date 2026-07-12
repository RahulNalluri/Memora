from datetime import UTC, datetime, timedelta

import pytest

from backend.app.core.config import Settings
from backend.app.core.security import InvalidAccessTokenError, JWTService


def make_settings(**overrides) -> Settings:
    values = {
        "jwt_secret_key": (
            "a-secure-test-secret-with-at-least-32-characters"
        ),
        "jwt_access_token_minutes": 30,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_access_token_round_trip() -> None:
    service = JWTService(settings=make_settings())
    now = datetime.now(UTC).replace(microsecond=0)

    token, expires_at = service.create_access_token(
        user_id=7,
        role="admin",
        now=now,
    )
    claims = service.decode_access_token(token)

    assert claims.user_id == 7
    assert claims.role == "admin"
    assert claims.expires_at == expires_at
    assert expires_at == now + timedelta(minutes=30)
    assert claims.token_id


def test_access_token_rejects_wrong_audience() -> None:
    token, _ = JWTService(
        settings=make_settings(jwt_audience="other-client")
    ).create_access_token(user_id=1, role="admin")

    with pytest.raises(
        InvalidAccessTokenError,
        match="invalid or expired",
    ):
        JWTService(settings=make_settings()).decode_access_token(token)


def test_access_token_rejects_expired_token() -> None:
    service = JWTService(settings=make_settings(jwt_access_token_minutes=5))
    token, _ = service.create_access_token(
        user_id=1,
        role="admin",
        now=datetime.now(UTC) - timedelta(minutes=10),
    )

    with pytest.raises(
        InvalidAccessTokenError,
        match="invalid or expired",
    ):
        service.decode_access_token(token)


def test_access_token_requires_aware_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        JWTService(settings=make_settings()).create_access_token(
            user_id=1,
            role="admin",
            now=datetime(2026, 7, 12, 8, 0),
        )
