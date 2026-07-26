from datetime import UTC, datetime

from backend.app.services.gmail_provider import (
    GmailMessageMapper,
    GmailProviderClient,
    GmailMessageMappingError,
)
from backend.app.services.email_sync import (
    EmailProviderMessageNotFoundError,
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

    def get_profile(self, *, account):
        return {"historyId": "history-2"}

    def list_history(
        self,
        *,
        account,
        start_history_id,
        page_token,
        max_results,
    ):
        raise AssertionError("Incremental history was not expected")

    def get_profile(self, *, account):
        return {"historyId": "history-2"}

    def list_history(
        self,
        *,
        account,
        start_history_id,
        page_token,
        max_results,
    ):
        raise AssertionError("Incremental history was not expected")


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
    assert result.messages[0].email_url == (
        "https://mail.google.com/mail/u/?authuser=rahul%40example.com"
        "#inbox/msg-1"
    )
    assert result.next_page_token == "page-2"
    assert result.sync_token is None
    assert result.sync_metadata == {
        "gmail_sync_mode": "full",
        "gmail_result_size_estimate": 2,
        "gmail_mapping_failures": [],
    }
    assert result.provider_metadata == {"provider": "gmail"}
    assert api_client.list_requests[0]["page_token"] == "page-1"
    assert api_client.list_requests[0]["max_results"] == 25
    assert api_client.list_requests[0]["query"] == (
        'after:2026/06/27 {job internship hiring career careers recruiter '
        'interview application assessment "job offer" "offer letter" '
        'placement hackathon scholarship stipend fellowship apprenticeship '
        'trainee graduate competition "coding challenge" "hiring challenge" '
        '"campus recruitment" startup founder entrepreneurship '
        '"funding opportunity" "business opportunity" discount coupon cashback '
        '"special offer" "limited time offer"}'
    )


def test_gmail_provider_marks_missing_message_as_deleted() -> None:
    class MissingMessageAPIClient(FakeGmailAPIClient):
        def get_message(self, *, account, message_id):
            if message_id == "msg-2":
                raise EmailProviderMessageNotFoundError(
                    "Requested entity was not found."
                )
            return super().get_message(
                account=account,
                message_id=message_id,
            )

    provider = GmailProviderClient(api_client=MissingMessageAPIClient())

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = None
        limit = 25

    result = provider.fetch_messages(Request())

    assert [message.external_message_id for message in result.messages] == [
        "msg-1"
    ]
    assert result.deleted_external_message_ids == ["msg-2"]
    assert result.sync_metadata["gmail_mapping_failures"] == []
    assert result.sync_metadata["gmail_missing_message_ids"] == ["msg-2"]


def test_gmail_provider_sets_profile_cursor_after_final_full_page() -> None:
    class FinalPageAPIClient(FakeGmailAPIClient):
        def list_messages(self, **kwargs):
            return {
                "messages": [{"id": "msg-1"}],
                "resultSizeEstimate": 1,
            }

    provider = GmailProviderClient(api_client=FinalPageAPIClient())

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = "page-final"
        sync_token = None
        limit = 25

    result = provider.fetch_messages(Request())

    assert result.next_page_token is None
    assert result.sync_token == "history-2"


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


def test_gmail_provider_filters_unrelated_recent_mail() -> None:
    class MixedInboxAPIClient(FakeGmailAPIClient):
        def get_message(self, *, account, message_id):
            return gmail_message(
                message_id=message_id,
                subject="Your monthly account statement",
                snippet="Your latest statement is ready to view.",
                labels=["INBOX", "UNREAD"],
            )

    api_client = MixedInboxAPIClient()
    provider = GmailProviderClient(api_client=api_client)

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = None
        limit = 25

    result = provider.fetch_messages(Request())

    assert result.messages == []
    assert api_client.list_requests[0]["query"].startswith("newer_than:30d ")


def test_gmail_provider_keeps_relevant_promotional_offer() -> None:
    class OfferAPIClient(FakeGmailAPIClient):
        def get_message(self, *, account, message_id):
            return gmail_message(
                message_id=message_id,
                subject="Member discount offer",
                snippet="Use this coupon before the sale ends.",
                labels=["INBOX", "UNREAD", "CATEGORY_PROMOTIONS"],
            )

    provider = GmailProviderClient(api_client=OfferAPIClient())

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = None
        limit = 25

    result = provider.fetch_messages(Request())

    assert len(result.messages) == 2
    assert all(message.category == "promotion" for message in result.messages)


def test_gmail_provider_uses_history_for_incremental_sync() -> None:
    class IncrementalAPIClient(FakeGmailAPIClient):
        def __init__(self) -> None:
            super().__init__()
            self.history_requests = []

        def list_messages(self, **kwargs):
            raise AssertionError("Full listing was not expected")

        def list_history(
            self,
            *,
            account,
            start_history_id,
            page_token,
            max_results,
        ):
            self.history_requests.append(
                {
                    "start_history_id": start_history_id,
                    "page_token": page_token,
                    "max_results": max_results,
                }
            )
            return {
                "history": [
                    {
                        "messagesAdded": [{"message": {"id": "msg-3"}}],
                        "labelsAdded": [{"message": {"id": "msg-3"}}],
                        "messagesDeleted": [{"message": {"id": "msg-2"}}],
                    }
                ],
                "historyId": "history-3",
            }

    api_client = IncrementalAPIClient()
    provider = GmailProviderClient(api_client=api_client)

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = "history-2"
        limit = 100

    result = provider.fetch_messages(Request())

    assert [message.external_message_id for message in result.messages] == [
        "msg-3"
    ]
    assert result.deleted_external_message_ids == ["msg-2"]
    assert result.sync_token == "history-3"
    assert result.sync_metadata["gmail_sync_mode"] == "incremental"
    assert api_client.history_requests == [
        {
            "start_history_id": "history-2",
            "page_token": None,
            "max_results": 100,
        }
    ]


def test_incremental_sync_does_not_advance_cursor_before_last_page() -> None:
    class IncrementalAPIClient(FakeGmailAPIClient):
        def list_history(self, **kwargs):
            return {
                "history": [],
                "historyId": "history-new",
                "nextPageToken": "history-page-2",
            }

    provider = GmailProviderClient(api_client=IncrementalAPIClient())

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = "history-old"
        limit = 100

    result = provider.fetch_messages(Request())

    assert result.next_page_token == "history-page-2"
    assert result.sync_token == "history-old"


def test_gmail_provider_uses_history_for_incremental_sync() -> None:
    class IncrementalAPIClient(FakeGmailAPIClient):
        def __init__(self) -> None:
            super().__init__()
            self.history_requests = []

        def list_messages(self, **kwargs):
            raise AssertionError("Full listing was not expected")

        def list_history(
            self,
            *,
            account,
            start_history_id,
            page_token,
            max_results,
        ):
            self.history_requests.append(
                {
                    "start_history_id": start_history_id,
                    "page_token": page_token,
                    "max_results": max_results,
                }
            )
            return {
                "history": [
                    {
                        "messagesAdded": [{"message": {"id": "msg-3"}}],
                        "labelsAdded": [{"message": {"id": "msg-3"}}],
                        "messagesDeleted": [{"message": {"id": "msg-2"}}],
                    }
                ],
                "historyId": "history-3",
            }

    api_client = IncrementalAPIClient()
    provider = GmailProviderClient(api_client=api_client)

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = "history-2"
        limit = 100

    result = provider.fetch_messages(Request())

    assert [message.external_message_id for message in result.messages] == [
        "msg-3"
    ]
    assert result.deleted_external_message_ids == ["msg-2"]
    assert result.sync_token == "history-3"
    assert result.sync_metadata["gmail_sync_mode"] == "incremental"
    assert api_client.history_requests == [
        {
            "start_history_id": "history-2",
            "page_token": None,
            "max_results": 100,
        }
    ]


def test_incremental_sync_does_not_advance_cursor_before_last_page() -> None:
    class IncrementalAPIClient(FakeGmailAPIClient):
        def list_history(self, **kwargs):
            return {
                "history": [],
                "historyId": "history-new",
                "nextPageToken": "history-page-2",
            }

    provider = GmailProviderClient(api_client=IncrementalAPIClient())

    class Request:
        account = FakeEmailAccount()
        since = None
        page_token = None
        sync_token = "history-old"
        limit = 100

    result = provider.fetch_messages(Request())

    assert result.next_page_token == "history-page-2"
    assert result.sync_token == "history-old"
