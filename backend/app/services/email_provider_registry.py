from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from backend.app.db.models import EmailAccount
from backend.app.core.config import Settings, get_settings
from backend.app.services.email_sync import EmailProviderClient
from backend.app.services.gmail_api_adapter import GmailAPIAdapter
from backend.app.services.gmail_provider import GmailProviderClient
from backend.app.services.gmail_transport import GmailHTTPTransport


EmailProviderFactory = Callable[[EmailAccount], EmailProviderClient]


class EmailProviderConfigValidator(Protocol):
    def __call__(
        self,
        *,
        account: EmailAccount,
    ) -> None:
        pass


class EmailProviderRegistryError(Exception):
    pass


class EmailProviderUnavailableError(EmailProviderRegistryError):
    pass


class UnsupportedEmailProviderError(EmailProviderRegistryError):
    pass


class EmailProviderConfigurationError(EmailProviderRegistryError):
    pass


class EmailProviderRegistry:
    def __init__(
        self,
        *,
        providers: dict[str, EmailProviderFactory] | None = None,
        validators: dict[str, EmailProviderConfigValidator] | None = None,
        gmail_api_adapter: GmailAPIAdapter | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._providers: dict[str, EmailProviderFactory] = {}
        self._validators: dict[str, EmailProviderConfigValidator] = {}

        if gmail_api_adapter is None and self.settings.gmail_oauth_persist_tokens:
            gmail_api_adapter = GmailAPIAdapter(
                transport=GmailHTTPTransport(settings=self.settings)
            )

        if gmail_api_adapter is not None:
            self.register(
                provider="gmail",
                factory=lambda account: GmailProviderClient(
                    api_client=gmail_api_adapter
                ),
            )

        for provider, factory in (providers or {}).items():
            self.register(provider=provider, factory=factory)

        for provider, validator in (validators or {}).items():
            self.register_validator(provider=provider, validator=validator)

    def register(
        self,
        *,
        provider: str,
        factory: EmailProviderFactory,
    ) -> None:
        normalized_provider = self._normalize_provider(provider)
        self._providers[normalized_provider] = factory

    def register_validator(
        self,
        *,
        provider: str,
        validator: EmailProviderConfigValidator,
    ) -> None:
        normalized_provider = self._normalize_provider(provider)
        self._validators[normalized_provider] = validator

    def get_client(
        self,
        *,
        account: EmailAccount,
    ) -> EmailProviderClient:
        provider = self._normalize_provider(account.provider)

        if provider == "manual":
            raise EmailProviderUnavailableError(
                "Manual email accounts cannot be synced automatically."
            )

        factory = self._providers.get(provider)

        if factory is None:
            if provider in self.supported_but_unconnected_providers():
                raise EmailProviderUnavailableError(
                    f"{provider} sync provider is not connected yet."
                )

            raise UnsupportedEmailProviderError(
                f"Unsupported email provider: {account.provider}"
            )

        validator = self._validators.get(provider)

        if validator is not None:
            try:
                validator(account=account)
            except EmailProviderRegistryError:
                raise
            except Exception as error:
                raise EmailProviderConfigurationError(
                    f"{provider} email provider configuration is invalid."
                ) from error

        return factory(account)

    def registered_providers(self) -> set[str]:
        return set(self._providers)

    def supported_but_unconnected_providers(self) -> set[str]:
        return {
            "gmail",
            "outlook",
            "yahoo",
            "imap",
        }

    def _normalize_provider(
        self,
        provider: str,
    ) -> str:
        normalized_provider = provider.strip().lower()

        if not normalized_provider:
            raise UnsupportedEmailProviderError(
                "Email provider cannot be empty."
            )

        return normalized_provider
