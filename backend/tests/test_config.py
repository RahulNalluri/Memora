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