from __future__ import annotations

import httpx

from backend.app.core.config import Settings
from backend.app.services.gmail_oauth import (
    GmailOAuthTokenExchangeError,
    GmailTokenBundle,
)
from backend.app.services.gmail_transport import GmailHTTPTransport


class FakeEmailAccount:
    id = 42
    provider = "gmail"
    email_address = "rahul@example.com"
    provider_metadata = {
        "gmail_scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
    }


class FakeTokenVault:
    def __init__(self, token: GmailTokenBundle | None) -> None:
        self.token = token
        self.stored_tokens: list[GmailTokenBundle] = []

    def load_tokens(self, *, email_account_id):
        assert email_account_id == 42
        return self.token

    def store_tokens(self, *, email_account_id, token_bundle):
        assert email_account_id == 42
        self.stored_tokens.append(token_bundle)
        self.token = token_bundle


class FakeOAuthClient:
    def refresh_access_token(self, *, refresh_token):
        assert refresh_token == "refresh-token"
        return GmailTokenBundle(
            access_token="new-access-token",
            refresh_token="refresh-token",
            expires_in=3600,
            scope="https://www.googleapis.com/auth/gmail.readonly",
            token_type="Bearer",
        )


class RejectedOAuthClient:
    def refresh_access_token(self, *, refresh_token):
        raise GmailOAuthTokenExchangeError("invalid_grant")


class FakeHTTPClient:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.requests = []

    def request(self, method, url, headers=None, params=None):
        self.requests.append(
            {
                "method": method,
                "url": url,
                "headers": headers or {},
                "params": params or {},
            }
        )
        response = self.responses.pop(0)
        response.request = httpx.Request(method, url)
        return response


def make_settings() -> Settings:
    return Settings(
        gmail_oauth_client_id="client-id",
        gmail_oauth_client_secret="client-secret",
        gmail_oauth_persist_tokens=True,
        _env_file=None,
    )


def token_bundle() -> GmailTokenBundle:
    return GmailTokenBundle(
        access_token="access-token",
        refresh_token="refresh-token",
        expires_in=3600,
        scope="https://www.googleapis.com/auth/gmail.readonly",
        token_type="Bearer",
    )


def test_transport_lists_messages_with_stored_access_token() -> None:
    client = FakeHTTPClient(
        [
            httpx.Response(
                200,
                json={
                    "messages": [{"id": "msg-1"}],
                    "nextPageToken": "page-2",
                },
            )
        ]
    )
    transport = GmailHTTPTransport(
        settings=make_settings(),
        token_vault=FakeTokenVault(token_bundle()),
        oauth_client=FakeOAuthClient(),
        client=client,
    )

    response = transport.list_account_messages(
        account=FakeEmailAccount(),
        gmail_user_id="me",
        page_token="page-1",
        max_results=50,
        query="after:2026/06/30",
    )

    assert response["messages"] == [{"id": "msg-1"}]
    request = client.requests[0]
    assert request["url"].endswith("/users/me/messages")
    assert request["headers"]["Authorization"] == "Bearer access-token"
    assert request["params"] == {
        "maxResults": 50,
        "pageToken": "page-1",
        "q": "after:2026/06/30",
    }


def test_transport_refreshes_token_after_unauthorized_response() -> None:
    token_vault = FakeTokenVault(token_bundle())
    client = FakeHTTPClient(
        [
            httpx.Response(401, json={"error": {"message": "expired"}}),
            httpx.Response(200, json={"id": "msg-1"}),
        ]
    )
    transport = GmailHTTPTransport(
        settings=make_settings(),
        token_vault=token_vault,
        oauth_client=FakeOAuthClient(),
        client=client,
    )

    response = transport.get_account_message(
        account=FakeEmailAccount(),
        gmail_user_id="me",
        message_id="msg-1",
    )

    assert response == {"id": "msg-1"}
    assert len(token_vault.stored_tokens) == 1
    assert client.requests[0]["headers"]["Authorization"] == "Bearer access-token"
    assert client.requests[1]["headers"]["Authorization"] == (
        "Bearer new-access-token"
    )


def test_transport_lists_history_with_cursor_and_page_token() -> None:
    client = FakeHTTPClient(
        [httpx.Response(200, json={"history": [], "historyId": "200"})]
    )
    transport = GmailHTTPTransport(
        settings=make_settings(),
        token_vault=FakeTokenVault(token_bundle()),
        oauth_client=FakeOAuthClient(),
        client=client,
    )

    response = transport.list_account_history(
        account=FakeEmailAccount(),
        gmail_user_id="me",
        start_history_id="100",
        page_token="page-2",
        max_results=100,
    )

    assert response["historyId"] == "200"
    request = client.requests[0]
    assert request["url"].endswith("/users/me/history")
    assert request["params"] == {
        "startHistoryId": "100",
        "maxResults": 100,
        "pageToken": "page-2",
    }


def test_transport_gets_profile_for_initial_history_cursor() -> None:
    client = FakeHTTPClient(
        [httpx.Response(200, json={"historyId": "300"})]
    )
    transport = GmailHTTPTransport(
        settings=make_settings(),
        token_vault=FakeTokenVault(token_bundle()),
        oauth_client=FakeOAuthClient(),
        client=client,
    )

    response = transport.get_account_profile(
        account=FakeEmailAccount(),
        gmail_user_id="me",
    )

    assert response == {"historyId": "300"}
    assert client.requests[0]["url"].endswith("/users/me/profile")


def test_transport_raises_gmail_transport_error_for_provider_failure() -> None:
    client = FakeHTTPClient(
        [
            httpx.Response(
                429,
                json={"error": {"message": "rate limited"}},
                headers={"Retry-After": "7"},
            )
        ]
    )
    transport = GmailHTTPTransport(
        settings=make_settings(),
        token_vault=FakeTokenVault(token_bundle()),
        oauth_client=FakeOAuthClient(),
        client=client,
    )

    try:
        transport.list_account_messages(
            account=FakeEmailAccount(),
            gmail_user_id="me",
            page_token=None,
            max_results=10,
        )
    except Exception as error:
        assert error.status_code == 429
        assert error.retry_after_seconds == 7
        assert "rate limited" in str(error)
    else:
        raise AssertionError("Expected Gmail transport failure")


def test_transport_requests_reconnect_when_refresh_token_is_rejected() -> None:
    client = FakeHTTPClient(
        [httpx.Response(401, json={"error": {"message": "expired"}})]
    )
    transport = GmailHTTPTransport(
        settings=make_settings(),
        token_vault=FakeTokenVault(token_bundle()),
        oauth_client=RejectedOAuthClient(),
        client=client,
    )

    try:
        transport.list_account_messages(
            account=FakeEmailAccount(),
            gmail_user_id="me",
            page_token=None,
            max_results=10,
        )
    except Exception as error:
        assert error.status_code == 401
        assert "Reconnect Gmail" in str(error)
    else:
        raise AssertionError("Expected Gmail reconnect failure")
