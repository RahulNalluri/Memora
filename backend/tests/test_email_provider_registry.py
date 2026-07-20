import pytest

from backend.app.services.email_provider_registry import (
    EmailProviderConfigurationError,
    EmailProviderRegistry,
    EmailProviderUnavailableError,
    UnsupportedEmailProviderError,
)
from backend.app.core.config import Settings

from backend.app.services.gmail_api_adapter import GmailAPIAdapter
from backend.app.services.gmail_provider import GmailProviderClient

class FakeEmailAccount:
    def __init__(
        self,
        provider: str = "gmail",
        provider_metadata: dict | None = None,
    ) -> None:
        self.provider = provider
        self.provider_metadata = provider_metadata or {}


class FakeEmailProviderClient:
    def __init__(self, account: FakeEmailAccount) -> None:
        self.account = account


def test_registry_returns_registered_provider_client() -> None:
    registry = EmailProviderRegistry(
        providers={
            "gmail": lambda account: FakeEmailProviderClient(account),
        }
    )
    account = FakeEmailAccount(provider="gmail")

    client = registry.get_client(account=account)

    assert isinstance(client, FakeEmailProviderClient)
    assert client.account is account


def test_registry_normalizes_provider_names() -> None:
    registry = EmailProviderRegistry()
    registry.register(
        provider=" GMAIL ",
        factory=lambda account: FakeEmailProviderClient(account),
    )
    account = FakeEmailAccount(provider=" gmail ")

    client = registry.get_client(account=account)

    assert isinstance(client, FakeEmailProviderClient)
    assert registry.registered_providers() == {"gmail"}


def test_registry_rejects_manual_provider() -> None:
    registry = EmailProviderRegistry()
    account = FakeEmailAccount(provider="manual")

    with pytest.raises(
        EmailProviderUnavailableError,
        match="Manual email accounts cannot be synced automatically.",
    ):
        registry.get_client(account=account)


@pytest.mark.parametrize(
    "provider",
    [
        "gmail",
        "outlook",
        "yahoo",
        "imap",
    ],
)
def test_registry_reports_supported_unconnected_provider(
    provider: str,
) -> None:
    registry = EmailProviderRegistry(
        settings=Settings(
            gmail_oauth_persist_tokens=False,
            _env_file=None,
        )
    )
    account = FakeEmailAccount(provider=provider)

    with pytest.raises(
        EmailProviderUnavailableError,
        match=f"{provider} sync provider is not connected yet.",
    ):
        registry.get_client(account=account)


def test_registry_rejects_unknown_provider() -> None:
    registry = EmailProviderRegistry()
    account = FakeEmailAccount(provider="protonmail")

    with pytest.raises(
        UnsupportedEmailProviderError,
        match="Unsupported email provider: protonmail",
    ):
        registry.get_client(account=account)


def test_registry_rejects_empty_provider() -> None:
    registry = EmailProviderRegistry()
    account = FakeEmailAccount(provider="   ")

    with pytest.raises(
        UnsupportedEmailProviderError,
        match="Email provider cannot be empty.",
    ):
        registry.get_client(account=account)


def test_registry_runs_provider_validator() -> None:
    validator_called = False

    def validator(*, account) -> None:
        nonlocal validator_called
        validator_called = True
        assert account.provider == "gmail"

    registry = EmailProviderRegistry(
        providers={
            "gmail": lambda account: FakeEmailProviderClient(account),
        },
        validators={
            "gmail": validator,
        },
    )
    account = FakeEmailAccount(provider="gmail")

    client = registry.get_client(account=account)

    assert isinstance(client, FakeEmailProviderClient)
    assert validator_called is True


def test_registry_raises_configuration_error_for_failed_validator() -> None:
    def validator(*, account) -> None:
        raise ValueError("Missing OAuth configuration")

    registry = EmailProviderRegistry(
        providers={
            "gmail": lambda account: FakeEmailProviderClient(account),
        },
        validators={
            "gmail": validator,
        },
    )
    account = FakeEmailAccount(provider="gmail")

    with pytest.raises(
        EmailProviderConfigurationError,
        match="gmail email provider configuration is invalid.",
    ):
        registry.get_client(account=account)


def test_registry_preserves_registry_errors_from_validator() -> None:
    def validator(*, account) -> None:
        raise EmailProviderUnavailableError("OAuth token is missing.")

    registry = EmailProviderRegistry(
        providers={
            "gmail": lambda account: FakeEmailProviderClient(account),
        },
        validators={
            "gmail": validator,
        },
    )
    account = FakeEmailAccount(provider="gmail")

    with pytest.raises(
        EmailProviderUnavailableError,
        match="OAuth token is missing.",
    ):
        registry.get_client(account=account)
        
def test_registry_can_register_gmail_adapter() -> None:
    class FakeGmailTransport:
        def list_user_messages(self, **kwargs):
            return {"messages": []}

        def get_user_message(self, **kwargs):
            return {}

    registry = EmailProviderRegistry(
        gmail_api_adapter=GmailAPIAdapter(
            transport=FakeGmailTransport()
        )
    )
    account = FakeEmailAccount(provider="gmail")

    client = registry.get_client(account=account)

    assert isinstance(client, GmailProviderClient)
    assert registry.registered_providers() == {"gmail"}


def test_registry_auto_registers_gmail_transport_when_token_persistence_enabled() -> None:
    registry = EmailProviderRegistry(
        settings=Settings(
            gmail_oauth_client_id="client-id",
            gmail_oauth_client_secret="client-secret",
            gmail_oauth_persist_tokens=True,
            _env_file=None,
        )
    )
    account = FakeEmailAccount(
        provider="gmail",
        provider_metadata={
            "gmail_scopes": [
                "https://www.googleapis.com/auth/gmail.readonly",
            ],
        },
    )

    client = registry.get_client(account=account)

    assert isinstance(client, GmailProviderClient)
    assert registry.registered_providers() == {"gmail"}
