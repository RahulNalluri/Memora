import pytest

from backend.app.services.email_sync import (
    EmailProviderMessageNotFoundError,
    EmailProviderRetryableError,
    EmailProviderSyncError,
)
from backend.app.services.gmail_api_adapter import (
    GmailAPIAdapter,
    GmailTransportError,
)


GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class FakeEmailAccount:
    id = 1
    provider = "gmail"
    email_address = "rahul@example.com"
    provider_metadata = {
        "gmail_scopes": [GMAIL_READONLY_SCOPE],
    }


class FakeGmailTransport:
    def __init__(self) -> None:
        self.list_requests = []
        self.get_requests = []

    def list_user_messages(
        self,
        *,
        gmail_user_id,
        page_token,
        max_results,
        query=None,
    ):
        self.list_requests.append(
            {
                "gmail_user_id": gmail_user_id,
                "page_token": page_token,
                "max_results": max_results,
                "query": query,
            }
        )
        return {"messages": [{"id": "msg-1"}]}

    def get_user_message(
        self,
        *,
        gmail_user_id,
        message_id,
    ):
        self.get_requests.append(
            {
                "gmail_user_id": gmail_user_id,
                "message_id": message_id,
            }
        )
        return {"id": message_id}

    def list_user_history(
        self,
        *,
        gmail_user_id,
        start_history_id,
        page_token,
        max_results,
    ):
        return {
            "history": [],
            "historyId": start_history_id,
        }

    def get_user_profile(self, *, gmail_user_id):
        return {"historyId": "history-current"}

    def list_user_history(
        self,
        *,
        gmail_user_id,
        start_history_id,
        page_token,
        max_results,
    ):
        return {
            "history": [],
            "historyId": start_history_id,
        }

    def get_user_profile(self, *, gmail_user_id):
        return {"historyId": "history-current"}


def test_adapter_requires_transport() -> None:
    adapter = GmailAPIAdapter()

    with pytest.raises(
        EmailProviderSyncError,
        match="Gmail auth is not configured",
    ):
        adapter.list_messages(
            account=FakeEmailAccount(),
            page_token=None,
            max_results=10,
        )


def test_adapter_lists_messages_through_transport() -> None:
    transport = FakeGmailTransport()
    adapter = GmailAPIAdapter(transport=transport)

    response = adapter.list_messages(
        account=FakeEmailAccount(),
        page_token="page-1",
        max_results=25,
        query="after:2026/06/27",
    )

    assert response == {"messages": [{"id": "msg-1"}]}
    assert transport.list_requests == [
        {
            "gmail_user_id": "me",
            "page_token": "page-1",
            "max_results": 25,
            "query": "after:2026/06/27",
        }
    ]


def test_adapter_uses_gmail_user_id_from_provider_metadata() -> None:
    class Account(FakeEmailAccount):
        provider_metadata = {
            "gmail_user_id": "primary",
            "gmail_scopes": [GMAIL_READONLY_SCOPE],
        }

    transport = FakeGmailTransport()
    adapter = GmailAPIAdapter(transport=transport)

    adapter.get_message(
        account=Account(),
        message_id="msg-1",
    )

    assert transport.get_requests == [
        {
            "gmail_user_id": "primary",
            "message_id": "msg-1",
        }
    ]


def test_adapter_prefers_account_aware_transport_methods() -> None:
    class AccountAwareTransport(FakeGmailTransport):
        def list_account_messages(
            self,
            *,
            account,
            gmail_user_id,
            page_token,
            max_results,
            query=None,
        ):
            self.list_requests.append(
                {
                    "account_id": account.id,
                    "gmail_user_id": gmail_user_id,
                    "page_token": page_token,
                    "max_results": max_results,
                    "query": query,
                }
            )
            return {"messages": [{"id": "msg-1"}]}

        def get_account_message(
            self,
            *,
            account,
            gmail_user_id,
            message_id,
        ):
            self.get_requests.append(
                {
                    "account_id": account.id,
                    "gmail_user_id": gmail_user_id,
                    "message_id": message_id,
                }
            )
            return {"id": message_id}

    transport = AccountAwareTransport()
    adapter = GmailAPIAdapter(transport=transport)

    adapter.list_messages(
        account=FakeEmailAccount(),
        page_token=None,
        max_results=10,
    )
    adapter.get_message(
        account=FakeEmailAccount(),
        message_id="msg-1",
    )

    assert transport.list_requests[0]["account_id"] == 1
    assert transport.get_requests[0]["account_id"] == 1


def test_adapter_rejects_missing_required_scope() -> None:
    class Account(FakeEmailAccount):
        provider_metadata = {
            "gmail_scopes": [],
        }

    adapter = GmailAPIAdapter(transport=FakeGmailTransport())

    with pytest.raises(
        EmailProviderSyncError,
        match="missing required read-only scope",
    ):
        adapter.list_messages(
            account=Account(),
            page_token=None,
            max_results=10,
        )


def test_adapter_can_disable_scope_validation() -> None:
    class Account(FakeEmailAccount):
        provider_metadata = {}

    transport = FakeGmailTransport()
    adapter = GmailAPIAdapter(
        transport=transport,
        validate_scopes=False,
    )

    response = adapter.list_messages(
        account=Account(),
        page_token=None,
        max_results=10,
    )

    assert response == {"messages": [{"id": "msg-1"}]}


def test_adapter_maps_retryable_transport_errors() -> None:
    class FailingTransport(FakeGmailTransport):
        def list_user_messages(self, **kwargs):
            raise GmailTransportError(
                "Gmail rate limited the request.",
                status_code=429,
                retry_after_seconds=3,
            )

    adapter = GmailAPIAdapter(transport=FailingTransport())

    with pytest.raises(EmailProviderRetryableError) as error_info:
        adapter.list_messages(
            account=FakeEmailAccount(),
            page_token=None,
            max_results=10,
        )

    assert error_info.value.status_code == 429
    assert error_info.value.retry_after_seconds == 3


def test_adapter_maps_non_retryable_transport_errors() -> None:
    class FailingTransport(FakeGmailTransport):
        def get_user_message(self, **kwargs):
            raise GmailTransportError(
                "Gmail rejected the request.",
                status_code=403,
            )

    adapter = GmailAPIAdapter(transport=FailingTransport())

    with pytest.raises(
        EmailProviderSyncError,
        match="Gmail rejected the request.",
    ):
        adapter.get_message(
            account=FakeEmailAccount(),
            message_id="msg-1",
        )


def test_adapter_maps_missing_gmail_message() -> None:
    class MissingMessageTransport(FakeGmailTransport):
        def get_user_message(self, **kwargs):
            raise GmailTransportError(
                "Requested entity was not found.",
                status_code=404,
            )

    adapter = GmailAPIAdapter(transport=MissingMessageTransport())

    with pytest.raises(EmailProviderMessageNotFoundError):
        adapter.get_message(
            account=FakeEmailAccount(),
            message_id="deleted-message",
        )


def test_adapter_lists_incremental_history() -> None:
    adapter = GmailAPIAdapter(transport=FakeGmailTransport())

    response = adapter.list_history(
        account=FakeEmailAccount(),
        start_history_id="history-1",
        page_token="page-2",
        max_results=50,
    )

    assert response["historyId"] == "history-1"


def test_adapter_maps_expired_history_cursor() -> None:
    class ExpiredHistoryTransport(FakeGmailTransport):
        def list_user_history(self, **kwargs):
            raise GmailTransportError("historyId too old", status_code=404)

    from backend.app.services.email_sync import (
        EmailIncrementalSyncCursorExpiredError,
    )

    adapter = GmailAPIAdapter(transport=ExpiredHistoryTransport())

    with pytest.raises(EmailIncrementalSyncCursorExpiredError):
        adapter.list_history(
            account=FakeEmailAccount(),
            start_history_id="old-history",
            page_token=None,
            max_results=50,
        )


def test_adapter_lists_incremental_history() -> None:
    adapter = GmailAPIAdapter(transport=FakeGmailTransport())

    response = adapter.list_history(
        account=FakeEmailAccount(),
        start_history_id="history-1",
        page_token="page-2",
        max_results=50,
    )

    assert response["historyId"] == "history-1"


def test_adapter_maps_expired_history_cursor() -> None:
    class ExpiredHistoryTransport(FakeGmailTransport):
        def list_user_history(self, **kwargs):
            raise GmailTransportError("historyId too old", status_code=404)

    from backend.app.services.email_sync import (
        EmailIncrementalSyncCursorExpiredError,
    )

    adapter = GmailAPIAdapter(transport=ExpiredHistoryTransport())

    with pytest.raises(EmailIncrementalSyncCursorExpiredError):
        adapter.list_history(
            account=FakeEmailAccount(),
            start_history_id="old-history",
            page_token=None,
            max_results=50,
        )
