from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime, parseaddr
from typing import Any, Protocol

from backend.app.db.models import EmailAccount
from backend.app.services.email_intelligence import EmailIntelligenceService
from backend.app.services.email_sync import (
    EmailProviderFetchRequest,
    EmailProviderFetchResult,
    EmailProviderRetryableError,
    EmailProviderSyncError,
    EmailSyncMessagePayload,
)

logger = logging.getLogger(__name__)

GMAIL_WEB_URL_TEMPLATE = "https://mail.google.com/mail/u/0/#inbox/{message_id}"
SKIPPED_GMAIL_LABELS = {"DRAFT", "TRASH"}


class GmailProviderError(Exception):
    pass


class GmailMessageMappingError(GmailProviderError):
    pass


class GmailAPIClient(Protocol):
    def list_messages(
        self,
        *,
        account: EmailAccount,
        page_token: str | None,
        max_results: int,
        query: str | None = None,
    ) -> dict[str, Any]:
        pass

    def get_message(
        self,
        *,
        account: EmailAccount,
        message_id: str,
    ) -> dict[str, Any]:
        pass


@dataclass(slots=True)
class GmailMessageMapper:
    default_category: str = "other"
    intelligence_service: EmailIntelligenceService = field(
        default_factory=EmailIntelligenceService
    )

    def to_sync_payload(
        self,
        raw_message: dict[str, Any],
    ) -> EmailSyncMessagePayload:
        message_id = self._required_text(
            raw_message.get("id"),
            field_name="Gmail message id",
        )
        thread_id = self._optional_text(raw_message.get("threadId"))
        snippet = self._optional_text(raw_message.get("snippet"))
        label_ids = self._normalize_labels(raw_message.get("labelIds"))

        if self._should_skip_message(label_ids):
            raise GmailMessageMappingError(
                "Gmail message is draft or trash and should not be synced."
            )

        headers = self._headers(raw_message)
        subject = self._optional_text(headers.get("subject")) or "No subject"
        sender_name, sender_email = self._parse_sender(headers.get("from"))
        received_at = self._received_at(
            raw_message=raw_message,
            headers=headers,
        )
        attachment_count = self._attachment_count(raw_message)
        label_category = self._category_from_labels(label_ids)
        intelligence = self.intelligence_service.analyze(
            subject=subject,
            snippet=snippet,
            label_category=label_category,
            label_importance_score=self._importance_score_from_labels(
                label_ids
            ),
            gmail_marked_important="IMPORTANT" in label_ids,
        )

        return EmailSyncMessagePayload(
            external_message_id=message_id,
            thread_id=thread_id,
            subject=intelligence.subject,
            sender_name=sender_name,
            sender_email=sender_email,
            received_at=received_at,
            category=intelligence.category,
            category_confidence=intelligence.category_confidence,
            status=self._status_from_labels(label_ids),
            importance_score=intelligence.importance_score,
            importance_reason=intelligence.importance_reason,
            is_action_required=intelligence.is_action_required,
            action_due_at=None,
            summary=intelligence.summary,
            snippet=intelligence.snippet,
            email_url=GMAIL_WEB_URL_TEMPLATE.format(message_id=message_id),
            has_attachments=attachment_count > 0,
            attachment_count=attachment_count,
            provider_labels=label_ids,
            email_metadata={
                "gmail_thread_id": thread_id,
                "gmail_history_cursor": self._optional_text(
                    raw_message.get("historyId")
                ),
                "briefing_kind": intelligence.briefing_kind,
            },
        )

    def _headers(
        self,
        raw_message: dict[str, Any],
    ) -> dict[str, str]:
        payload = raw_message.get("payload") or {}
        raw_headers = payload.get("headers") or []
        headers: dict[str, str] = {}

        for header in raw_headers:
            name = self._optional_text(header.get("name"))
            value = self._optional_text(header.get("value"))

            if name and value:
                headers[name.lower()] = value

        return headers

    def _parse_sender(
        self,
        value: str | None,
    ) -> tuple[str | None, str]:
        if not value:
            raise GmailMessageMappingError("Gmail message is missing From header.")

        sender_name, sender_email = parseaddr(value)
        sender_email = sender_email.strip().lower()

        if (
            not sender_email
            or "@" not in sender_email
            or "." not in sender_email.partition("@")[2]
            or " " in sender_email
        ):
            raise GmailMessageMappingError("Gmail message sender is invalid.")

        return self._optional_text(sender_name), sender_email

    def _received_at(
        self,
        *,
        raw_message: dict[str, Any],
        headers: dict[str, str],
    ) -> datetime:
        internal_date = self._optional_text(raw_message.get("internalDate"))

        if internal_date is not None:
            try:
                timestamp_ms = int(internal_date)
                return datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC)
            except ValueError as error:
                raise GmailMessageMappingError(
                    "Gmail internalDate must be milliseconds since epoch."
                ) from error

        date_header = self._optional_text(headers.get("date"))

        if date_header is None:
            raise GmailMessageMappingError(
                "Gmail message is missing both internalDate and Date header."
            )

        try:
            parsed = parsedate_to_datetime(date_header)
        except (TypeError, ValueError) as error:
            raise GmailMessageMappingError(
                "Gmail Date header could not be parsed."
            ) from error

        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return parsed.replace(tzinfo=UTC)

        return parsed.astimezone(UTC)

    def _normalize_labels(
        self,
        values: Any,
    ) -> list[str]:
        if not values:
            return []

        labels: list[str] = []

        for value in values:
            label = self._optional_text(value)

            if label and label not in labels:
                labels.append(label)

        return labels

    def _should_skip_message(
        self,
        label_ids: list[str],
    ) -> bool:
        return any(label in SKIPPED_GMAIL_LABELS for label in label_ids)

    def _status_from_labels(
        self,
        label_ids: list[str],
    ) -> str:
        if "UNREAD" in label_ids:
            return "unread"

        return "read"

    def _category_from_labels(
        self,
        label_ids: list[str],
    ) -> str:
        if "SPAM" in label_ids:
            return "spam"

        if "CATEGORY_PROMOTIONS" in label_ids:
            return "promotion"

        if "CATEGORY_SOCIAL" in label_ids:
            return "personal"

        if "CATEGORY_UPDATES" in label_ids or "CATEGORY_FORUMS" in label_ids:
            return "newsletter"

        if "IMPORTANT" in label_ids:
            return "important"

        if "CATEGORY_PRIMARY" in label_ids:
            return "personal"

        return self.default_category

    def _importance_score_from_labels(
        self,
        label_ids: list[str],
    ) -> int:
        if "SPAM" in label_ids:
            return 0

        if "IMPORTANT" in label_ids:
            return 8

        if "CATEGORY_PRIMARY" in label_ids:
            return 5

        if "CATEGORY_UPDATES" in label_ids:
            return 4

        if "CATEGORY_SOCIAL" in label_ids:
            return 3

        if "CATEGORY_PROMOTIONS" in label_ids:
            return 2

        return 3

    def _attachment_count(
        self,
        raw_message: dict[str, Any],
    ) -> int:
        return self._count_attachments(raw_message.get("payload") or {})

    def _count_attachments(
        self,
        part: dict[str, Any],
    ) -> int:
        count = 0
        filename = self._optional_text(part.get("filename"))
        body = part.get("body") or {}

        if filename and body.get("attachmentId"):
            count += 1

        for child in part.get("parts") or []:
            count += self._count_attachments(child)

        return count

    def _required_text(
        self,
        value: Any,
        *,
        field_name: str,
    ) -> str:
        text = self._optional_text(value)

        if not text:
            raise GmailMessageMappingError(f"{field_name} is required.")

        return text

    def _optional_text(
        self,
        value: Any,
    ) -> str | None:
        if value is None:
            return None

        text = str(value).strip()
        return text or None


@dataclass(slots=True)
class GmailProviderClient:
    api_client: GmailAPIClient
    mapper: GmailMessageMapper = field(default_factory=GmailMessageMapper)

    def fetch_messages(
        self,
        request: EmailProviderFetchRequest,
    ) -> EmailProviderFetchResult:
        try:
            list_response = self.api_client.list_messages(
                account=request.account,
                page_token=request.page_token,
                max_results=request.limit,
                query=self._query_from_since(request.since),
            )
        except EmailProviderRetryableError:
            raise
        except EmailProviderSyncError:
            raise
        except Exception as error:
            raise EmailProviderSyncError("Gmail message listing failed.") from error

        messages: list[EmailSyncMessagePayload] = []
        failed_message_ids: list[str] = []

        for item in list_response.get("messages") or []:
            message_id = self.mapper._optional_text(item.get("id"))

            if not message_id:
                continue

            try:
                raw_message = self.api_client.get_message(
                    account=request.account,
                    message_id=message_id,
                )
                messages.append(self.mapper.to_sync_payload(raw_message))

            except GmailMessageMappingError:
                failed_message_ids.append(message_id)
                logger.warning(
                    "Gmail message skipped during mapping",
                    extra={"gmail_message_id": message_id},
                    exc_info=True,
                )

            except EmailProviderRetryableError:
                raise

            except Exception:
                failed_message_ids.append(message_id)
                logger.exception(
                    "Gmail message fetch failed",
                    extra={"gmail_message_id": message_id},
                )

        return EmailProviderFetchResult(
            messages=messages,
            next_page_token=self.mapper._optional_text(
                list_response.get("nextPageToken")
            ),
            sync_token=self.mapper._optional_text(
                list_response.get("historyId")
            ),
            sync_metadata={
                "gmail_result_size_estimate": list_response.get(
                    "resultSizeEstimate"
                ),
                "gmail_mapping_failures": failed_message_ids,
            },
            provider_metadata={
                "provider": "gmail",
            },
        )

    def _query_from_since(
        self,
        since: datetime | None,
    ) -> str | None:
        if since is None:
            return None

        resolved_since = since.astimezone(UTC)
        return f"after:{resolved_since.strftime('%Y/%m/%d')}"
