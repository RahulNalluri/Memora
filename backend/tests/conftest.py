import pytest

from backend.app.core.config import Settings


@pytest.fixture(autouse=True)
def deterministic_auth_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        auth_required=False,
        jwt_secret_key=(
            "a-secure-test-secret-with-at-least-32-characters"
        ),
        _env_file=None,
    )
    monkeypatch.setattr(
        "backend.app.api.dependencies.get_settings",
        lambda: settings,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.auth.get_settings",
        lambda: settings,
    )
