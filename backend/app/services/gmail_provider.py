from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime, parseaddr
from typing import Any, Protocol
from urllib.parse import quote

from backend.app.db.models import EmailAccount
from backend.app.services.email_intelligence import (
    OPPORTUNITY_TERMS,
    EmailIntelligenceService,
)
from backend.app.services.email_sync import (
    EmailProviderFetchRequest,
    EmailProviderFetchResult,
    EmailProviderMessageNotFoundError,
    EmailProviderRetryableError,
    EmailProviderSyncError,
    EmailSyncMessagePayload,
)

logger = logging.getLogger(__name__)

GMAIL_WEB_URL_TEMPLATE = "https://mail.google.com/mail/u/0/#inbox/{message_id}"
GMAIL_ACCOUNT_WEB_URL_TEMPLATE = (
    "https://mail.google.com/mail/u/?authuser={email_address}#inbox/{message_id}"
)
SKIPPED_GMAIL_LABELS = {"DRAFT", "TRASH"}
GMAIL_CAREER_QUERY = (
    '{job internship hiring career careers recruiter interview application '
    'assessment "job offer" "offer letter" placement hackathon scholarship '
    'stipend fellowship apprenticeship trainee graduate competition '
    '"coding challenge" "hiring challenge" "campus recruitment" '
    'startup founder entrepreneurship "funding opportunity" '
    '"business opportunity" '
    'discount coupon cashback "special offer" "limited time offer"}'
)
CAREER_SYNC_TERMS = OPPORTUNITY_TERMS + ("interview", "recruiting")
OFFER_SYNC_TERMS = (
    "discount",
    "coupon",
    "cashback",
    "special offer",
    "limited-time offer",
    "limited time offer",
    "sale ends",
    "save up to",
)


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

    def list_history(
        self,
        *,
        account: EmailAccount,
        start_history_id: str,
        page_token: str | None,
        max_results: int,
    ) -> dict[str, Any]:
        pass

    def get_profile(self, *, account: EmailAccount) -> dict[str, Any]:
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
        *,
        account_email_address: str | None = None,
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
            email_url=(
                GMAIL_ACCOUNT_WEB_URL_TEMPLATE.format(
                    email_address=quote(account_email_address, safe=""),
                    message_id=message_id,
                )
                if account_email_address
                else GMAIL_WEB_URL_TEMPLATE.format(message_id=message_id)
            ),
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
        if request.sync_token:
            return self._fetch_incremental_messages(request)

        return self._fetch_full_messages(request)

    def _fetch_full_messages(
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

        message_ids = self._message_ids(list_response.get("messages"))
        (
            messages,
            failed_message_ids,
            missing_message_ids,
        ) = self._fetch_message_payloads(
            account=request.account,
            message_ids=message_ids,
        )
        next_page_token = self.mapper._optional_text(
            list_response.get("nextPageToken")
        )
        sync_token = None

        if not next_page_token:
            sync_token = self._profile_history_id(request.account)

        return EmailProviderFetchResult(
            messages=messages,
            next_page_token=next_page_token,
            sync_token=sync_token,
            deleted_external_message_ids=missing_message_ids,
            sync_metadata={
                "gmail_sync_mode": "full",
                "gmail_result_size_estimate": list_response.get(
                    "resultSizeEstimate"
                ),
                "gmail_mapping_failures": failed_message_ids,
                **(
                    {"gmail_missing_message_ids": missing_message_ids}
                    if missing_message_ids
                    else {}
                ),
            },
            provider_metadata={
                "provider": "gmail",
            },
        )

    def _fetch_incremental_messages(
        self,
        request: EmailProviderFetchRequest,
    ) -> EmailProviderFetchResult:
        try:
            history_response = self.api_client.list_history(
                account=request.account,
                start_history_id=request.sync_token or "",
                page_token=request.page_token,
                max_results=request.limit,
            )
        except EmailProviderRetryableError:
            raise
        except EmailProviderSyncError:
            raise
        except Exception as error:
            raise EmailProviderSyncError("Gmail history listing failed.") from error

        changed_ids, deleted_ids = self._history_message_ids(history_response)
        (
            messages,
            failed_message_ids,
            missing_message_ids,
        ) = self._fetch_message_payloads(
            account=request.account,
            message_ids=changed_ids,
        )
        next_page_token = self.mapper._optional_text(
            history_response.get("nextPageToken")
        )
        latest_history_id = self.mapper._optional_text(
            history_response.get("historyId")
        )

        return EmailProviderFetchResult(
            messages=messages,
            next_page_token=next_page_token,
            sync_token=(
                request.sync_token
                if next_page_token
                else latest_history_id or request.sync_token
            ),
            deleted_external_message_ids=list(
                dict.fromkeys([*deleted_ids, *missing_message_ids])
            ),
            sync_metadata={
                "gmail_sync_mode": "incremental",
                "gmail_history_events": len(history_response.get("history") or []),
                "gmail_mapping_failures": failed_message_ids,
                **(
                    {"gmail_missing_message_ids": missing_message_ids}
                    if missing_message_ids
                    else {}
                ),
            },
            provider_metadata={"provider": "gmail"},
        )

    def _fetch_message_payloads(
        self,
        *,
        account: EmailAccount,
        message_ids: list[str],
    ) -> tuple[list[EmailSyncMessagePayload], list[str], list[str]]:
        messages: list[EmailSyncMessagePayload] = []
        failed_message_ids: list[str] = []
        missing_message_ids: list[str] = []

        for message_id in message_ids:
            try:
                raw_message = self.api_client.get_message(
                    account=account,
                    message_id=message_id,
                )
                payload = self.mapper.to_sync_payload(
                    raw_message,
                    account_email_address=account.email_address,
                )
                if self._is_career_message(payload):
                    messages.append(payload)
            except GmailMessageMappingError:
                failed_message_ids.append(message_id)
                logger.warning(
                    "Gmail message skipped during mapping",
                    extra={"gmail_message_id": message_id},
                    exc_info=True,
                )
            except EmailProviderMessageNotFoundError:
                missing_message_ids.append(message_id)
                logger.info(
                    "Gmail message no longer exists; marking it deleted",
                    extra={"gmail_message_id": message_id},
                )
            except EmailProviderRetryableError:
                raise
            except Exception:
                failed_message_ids.append(message_id)
                logger.exception(
                    "Gmail message fetch failed",
                    extra={"gmail_message_id": message_id},
                )

        return messages, failed_message_ids, missing_message_ids

    def _message_ids(self, items: Any) -> list[str]:
        return list(
            dict.fromkeys(
                message_id
                for item in items or []
                if isinstance(item, dict)
                if (message_id := self.mapper._optional_text(item.get("id")))
            )
        )

    def _history_message_ids(
        self,
        response: dict[str, Any],
    ) -> tuple[list[str], list[str]]:
        changed: list[str] = []
        deleted: list[str] = []

        for history in response.get("history") or []:
            if not isinstance(history, dict):
                continue

            for key in ("messagesAdded", "labelsAdded", "labelsRemoved"):
                changed.extend(self._nested_history_ids(history.get(key)))

            deleted.extend(
                self._nested_history_ids(history.get("messagesDeleted"))
            )

            if not any(
                history.get(key)
                for key in (
                    "messagesAdded",
                    "messagesDeleted",
                    "labelsAdded",
                    "labelsRemoved",
                )
            ):
                changed.extend(self._message_ids(history.get("messages")))

        deleted_ids = list(dict.fromkeys(deleted))
        deleted_set = set(deleted_ids)
        changed_ids = [
            message_id
            for message_id in dict.fromkeys(changed)
            if message_id not in deleted_set
        ]
        return changed_ids, deleted_ids

    def _nested_history_ids(self, items: Any) -> list[str]:
        return self._message_ids(
            item.get("message")
            for item in items or []
            if isinstance(item, dict)
        )

    def _profile_history_id(self, account: EmailAccount) -> str | None:
        try:
            profile = self.api_client.get_profile(account=account)
        except EmailProviderRetryableError:
            raise
        except EmailProviderSyncError:
            raise
        except Exception as error:
            raise EmailProviderSyncError("Gmail profile fetch failed.") from error

        return self.mapper._optional_text(profile.get("historyId"))

    def _is_career_message(self, payload: EmailSyncMessagePayload) -> bool:
        if payload.category == "spam":
            return False

        searchable_text = " ".join(
            value
            for value in (payload.subject, payload.snippet, payload.summary)
            if value
        ).casefold()
        return any(
            term in searchable_text
            for term in CAREER_SYNC_TERMS + OFFER_SYNC_TERMS
        )

    def _query_from_since(
        self,
        since: datetime | None,
    ) -> str:
        if since is None:
            return f"newer_than:30d {GMAIL_CAREER_QUERY}"

        resolved_since = since.astimezone(UTC)
        return (
            f"after:{resolved_since.strftime('%Y/%m/%d')} "
            f"{GMAIL_CAREER_QUERY}"
        )
