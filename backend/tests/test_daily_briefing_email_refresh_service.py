from types import SimpleNamespace

from backend.app.services.daily_briefing_email_refresh import (
    DAILY_BRIEFING_SYNC_MAX_PAGES,
    DAILY_BRIEFING_SYNC_MAX_RETRIES,
    DAILY_BRIEFING_SYNC_PAGE_SIZE,
    DailyBriefingEmailRefreshService,
)


class FakeEmailService:
    def __init__(self, accounts) -> None:
        self.accounts = {account.id: account for account in accounts}

    def get_account(self, *, email_account_id: int, user_id: int):
        account = self.accounts.get(email_account_id)
        if account is None or account.user_id != user_id:
            return None
        return account


class FakeProviderRegistry:
    def __init__(self, failing_ids=None) -> None:
        self.failing_ids = set(failing_ids or [])

    def get_client(self, *, account):
        if account.id in self.failing_ids:
            raise RuntimeError("provider unavailable")
        return f"client-{account.id}"


class FakeSyncService:
    def __init__(self) -> None:
        self.calls = []

    def sync_account(self, **kwargs):
        self.calls.append(kwargs)


def account(account_id: int, status: str = "active"):
    return SimpleNamespace(
        id=account_id,
        user_id=1,
        status=status,
    )


def test_refresh_accounts_syncs_each_selected_active_account() -> None:
    sync_service = FakeSyncService()
    service = DailyBriefingEmailRefreshService(
        db=object(),
        email_service=FakeEmailService([account(1), account(2)]),
        provider_registry=FakeProviderRegistry(),
        sync_service=sync_service,
    )

    result = service.refresh_accounts(
        email_account_ids=[1, 1, 2],
        user_id=1,
    )

    assert result.attempted_account_ids == [1, 2]
    assert result.refreshed_account_ids == [1, 2]
    assert result.failed_account_ids == []
    assert [call["email_account_id"] for call in sync_service.calls] == [1, 2]
    assert sync_service.calls[0]["page_size"] == DAILY_BRIEFING_SYNC_PAGE_SIZE
    assert sync_service.calls[0]["max_pages"] == DAILY_BRIEFING_SYNC_MAX_PAGES
    assert sync_service.calls[0]["max_retries"] == DAILY_BRIEFING_SYNC_MAX_RETRIES


def test_refresh_accounts_isolates_provider_and_account_failures() -> None:
    sync_service = FakeSyncService()
    service = DailyBriefingEmailRefreshService(
        db=object(),
        email_service=FakeEmailService(
            [account(1), account(2), account(3, status="paused")]
        ),
        provider_registry=FakeProviderRegistry(failing_ids={2}),
        sync_service=sync_service,
    )

    result = service.refresh_accounts(
        email_account_ids=[1, 2, 3, 999],
        user_id=1,
    )

    assert result.refreshed_account_ids == [1]
    assert result.failed_account_ids == [2, 3, 999]
    assert [call["email_account_id"] for call in sync_service.calls] == [1]
