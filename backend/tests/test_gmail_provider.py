from datetime import UTC, datetime

from backend.app.services.gmail_provider import (
    GmailMessageMapper,
    GmailProviderClient,
    GmailMessageMappingError,
)


class FakeEmailAccount:
    provider = "gmail"
    email_address = "rahul@example.com"


def gmail_message(
    *,
    message_id: str = "msg-1",
    thread_id: str = "thread-1",
    from_header: str = "Careers Team <careers@example.com>",
    subject: str = "Interview confirmation",
    internal_date: str | None = "1782630000000",
    labels: list[str] | None = None,
    snippet: str = "Please confirm your availability.",
):
    message = {
        "id": message_id,
        "threadId": thread_id,
        "historyId": "history-1",
        "labelIds": labels or ["INBOX", "UNREAD", "IMPORTANT"],
        "snippet": snippet,
        "payload": {
            "headers": [
                {"name": "From", "value": from_header},
                {"name": "Subject", "value": subject},
                {"name": "Date", "value": "Sun, 28 Jun 2026 07:00:00 +0000"},
            ],
            "parts": [
                {
                    "filename": "offer.pdf",
                    "body": {"attachmentId": "att-1"},
                }
            ],
        },
    }

    if internal_date is not None:
        message["internalDate"] = internal_date

    return message


def test_gmail_mapper_maps_message_to_sync_payload() -> None:
    mapper = GmailMessageMapper()

    payload = mapper.to_sync_payload(gmail_message())

    assert payload.external_message_id == "msg-1"
    assert payload.thread_id == "thread-1"
    assert payload.subject == "Interview confirmation"
    assert payload.sender_name == "Careers Team"
    assert payload.sender_email == "careers@example.com"
    assert payload.received_at.tzinfo == UTC
    assert payload.status == "unread"
    assert payload.category == "important"
    assert payload.importance_score == 8
    assert payload.importance_reason == (
        "The message requests action: please confirm."
    )
    assert payload.category_confidence == 0.95
    assert payload.is_action_required is True
    assert payload.summary == "Please confirm your availability."
    assert payload.has_attachments is True
    assert payload.attachment_count == 1
    assert payload.provider_labels == ["INBOX", "UNREAD", "IMPORTANT"]
    assert payload.email_metadata == {
        "gmail_thread_id": "thread-1",
        "gmail_history_cursor": "history-1",
        "briefing_kind": "important",
    }


def test_gmail_mapper_defaults_missing_subject() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(subject="   ")

    payload = mapper.to_sync_payload(raw_message)

    assert payload.subject == "No subject"


def test_gmail_mapper_rejects_missing_sender() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(from_header="")

    try:
        mapper.to_sync_payload(raw_message)
        raise AssertionError("Expected GmailMessageMappingError")
    except GmailMessageMappingError as error:
        assert "missing From header" in str(error)


def test_gmail_mapper_rejects_invalid_internal_date() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(internal_date="not-a-number")

    try:
        mapper.to_sync_payload(raw_message)
        raise AssertionError("Expected GmailMessageMappingError")
    except GmailMessageMappingError as error:
        assert "internalDate must be milliseconds" in str(error)


def test_gmail_mapper_uses_date_header_when_internal_date_missing() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(internal_date=None)

    payload = mapper.to_sync_payload(raw_message)

    assert payload.received_at == datetime(2026, 6, 28, 7, 0, tzinfo=UTC)


def test_gmail_mapper_skips_draft_messages() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(labels=["DRAFT"])

    try:
        mapper.to_sync_payload(raw_message)
        raise AssertionError("Expected GmailMessageMappingError")
    except GmailMessageMappingError as error:
        assert "draft or trash" in str(error)


def test_gmail_mapper_skips_trash_messages() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(labels=["TRASH"])

    try:
        mapper.to_sync_payload(raw_message)
        raise AssertionError("Expected GmailMessageMappingError")
    except GmailMessageMappingError as error:
        assert "draft or trash" in str(error)


def test_gmail_mapper_maps_promotions_category() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(
        labels=["CATEGORY_PROMOTIONS"],
        snippet="Save on your next purchase.",
    )

    payload = mapper.to_sync_payload(raw_message)

    assert payload.category == "promotion"
    assert payload.importance_score == 2
    assert payload.status == "read"


def test_gmail_mapper_detects_newsletter_opportunity() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(
        subject="Work at Adobe through University Hackathon",
        snippet="Applications are open for an internship.",
        labels=["INBOX", "UNREAD", "CATEGORY_UPDATES"],
    )

    payload = mapper.to_sync_payload(raw_message)

    assert payload.category == "work"
    assert payload.importance_score == 7
    assert payload.importance_reason == "Detected an internship opportunity."
    assert payload.email_metadata["briefing_kind"] == "opportunity"


def test_gmail_mapper_maps_spam_category() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(labels=["SPAM"])

    payload = mapper.to_sync_payload(raw_message)

    assert payload.category == "spam"
    assert payload.importance_score == 0


def test_gmail_mapper_maps_social_as_personal() -> None:
    mapper = GmailMessageMapper()
    raw_message = gmail_message(
        labels=["CATEGORY_SOCIAL"],
        snippet="Someone mentioned you in a post.",
    )

    payload = mapper.to_sync_payload(raw_message)

    assert payload.category == "personal"
    assert payload.importance_score == 3


class FakeGmailAPIClient:
    def __init__(self) -> None:
        self.list_requests = []
        self.get_requests = []

    def list_messages(
        self,
        *,
        account,
        page_token,
        max_results,
        query=None,
    ):
        self.list_requests.append(
            {
                "account": account,
                "page_token": page_token,
                "max_results": max_results,
                "query": query,
            }
        )

        return {
            "messages": [
                {"id": "msg-1"},
                {"id": "msg-2"},
            ],
            "nextPageToken": "page-2",
            "historyId": "history-2",
            "resultSizeEstimate": 2,
        }

    def get_message(
        self,
        *,
        account,
        message_id,
    ):
        self.get_requests.append(
            {
                "account": account,
                "message_id": message_id,
            }
        )

        return gmail_message(message_id=message_id)


def test_gmail_provider_fetches_and_maps_messages() -> None:
    api_client = FakeGmailAPIClient()
    provider = GmailProviderClient(api_client=api_client)

    class Request:
        account = FakeEmailAccount()
        since = datetime(2026, 6, 27, 10, 0, tzinfo=UTC)
        page_token = "page-1"
        sync_token = None
        limit = 25

    result = provider.fetch_messages(Request())

    assert len(result.messages) == 2
    assert result.messages[0].external_message_id == "msg-1"
    assert result.messages[1].external_message_id == "msg-2"
    assert result.next_page_token == "page-2"
    assert result.sync_token == "history-2"
    assert result.sync_metadata == {
        "gmail_result_size_estimate": 2,
        "gmail_mapping_failures": [],
    }
    assert result.provider_metadata == {"provider": "gmail"}
    assert api_client.list_requests[0]["page_token"] == "page-1"
    assert api_client.list_requests[0]["max_results"] == 25
    assert api_client.list_requests[0]["query"] == "after:2026/06/27"


def test_gmail_provider_skips_unmappable_message() -> None:
    class BrokenGmailAPIClient(FakeGmailAPIClient):
        def get_message(
            self,
            *,
            account,
            message_id,
        ):
            if message_id == "msg-2":
                return gmail_message(
                    message_id=message_id,
                    from_header="",
                )

            return gmail_message(message_id=message_id)

    provider = GmailProviderClient(api_client=BrokenGmailAPIClient())

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = None
        limit = 25

    result = provider.fetch_messages(Request())

    assert len(result.messages) == 1
    assert result.messages[0].external_message_id == "msg-1"
    assert result.sync_metadata["gmail_mapping_failures"] == ["msg-2"]
