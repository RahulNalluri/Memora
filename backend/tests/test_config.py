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


def test_settings_parse_comma_separated_public_only_models() -> None:
    settings = Settings(
        llm_fallback_models=["public-a", "public-b"],
        llm_public_only_models=" public-a, public-b ",
        _env_file=None,
    )

    assert settings.llm_public_only_models == [
        "public-a",
        "public-b",
    ]


def test_settings_rejects_unknown_public_only_model() -> None:
    with pytest.raises(
        ValidationError,
        match="must also be configured",
    ):
        Settings(
            llm_model="primary-model",
            llm_fallback_models=["fallback-model"],
            llm_public_only_models=["misspelled-model"],
            _env_file=None,
        )


def test_settings_matches_public_only_model_without_free_suffix() -> None:
    settings = Settings(
        llm_fallback_models=["public-model:free"],
        llm_public_only_models=["public-model"],
        _env_file=None,
    )

    assert settings.llm_public_only_models == ["public-model"]


def test_settings_define_separate_interactive_and_background_budgets() -> None:
    settings = Settings(_env_file=None)

    assert settings.llm_interactive_request_timeout_seconds == 15
    assert settings.llm_interactive_total_timeout_seconds == 30
    assert settings.llm_interactive_max_retries == 0
    assert settings.llm_request_timeout_seconds == 60
    assert settings.llm_background_total_timeout_seconds == 240
