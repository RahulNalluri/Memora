import pytest
from pydantic import ValidationError

from backend.app.core.config import Settings


def test_settings_accept_valid_default_timezone() -> None:
    settings = Settings(
        default_timezone="Asia/Kolkata",
        _env_file=None,
    )

    assert settings.default_timezone == "Asia/Kolkata"


def test_settings_strips_default_timezone() -> None:
    settings = Settings(
        default_timezone=" UTC ",
        _env_file=None,
    )

    assert settings.default_timezone == "UTC"


def test_settings_rejects_unknown_default_timezone() -> None:
    with pytest.raises(
        ValidationError,
        match="Unknown default_timezone",
    ):
        Settings(
            default_timezone="Invalid/Timezone",
            _env_file=None,
        )


def test_settings_rejects_short_jwt_secret() -> None:
    with pytest.raises(
        ValidationError,
        match="at least 32 characters",
    ):
        Settings(jwt_secret_key="too-short", _env_file=None)


def test_production_rejects_development_jwt_secret() -> None:
    with pytest.raises(
        ValidationError,
        match="unique JWT_SECRET_KEY",
    ):
        Settings(environment="production", _env_file=None)


def test_settings_parse_comma_separated_llm_fallback_models() -> None:
    settings = Settings(
        llm_fallback_models=" model-a, model-b, model-a ",
        _env_file=None,
    )

    assert settings.llm_fallback_models == [
        "model-a",
        "model-b",
        "model-a",
    ]
