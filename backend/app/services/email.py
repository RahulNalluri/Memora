from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import EmailAccount, EmailMessage
from backend.app.services.email_intelligence import OPPORTUNITY_TERMS
from backend.app.schemas.email import (
    EmailAccountCreateRequest,
    EmailMessageCreateRequest,
)

logger = logging.getLogger(__name__)


VALID_EMAIL_ACCOUNT_STATUSES = {
    "active",
    "paused",
    "disconnected",
    "archived",
}
VALID_EMAIL_MESSAGE_STATUSES = {
    "unread",
    "read",
    "archived",
}
VALID_EMAIL_MESSAGE_CATEGORIES = {
    "important",
    "personal",
    "work",
    "newsletter",
    "promotion",
    "spam",
    "other",
}
DAILY_BRIEFING_OPPORTUNITY_TERMS = OPPORTUNITY_TERMS + (
    "interview",
    "admission",
    "application deadline",
)
DAILY_BRIEFING_OFFER_TERMS = (
    "discount",
    "coupon",
    "cashback",
    "limited-time offer",
    "limited time offer",
    "special offer",
    "member offer",
    "sale ends",
    "save up to",
    "free trial",
)
DAILY_BRIEFING_CANDIDATE_LIMIT = 200


def daily_briefing_email_kind(message: EmailMessage) -> str:
    searchable_text = " ".join(
        value
        for value in (
            message.subject,
            message.summary,
            message.snippet,
            message.importance_reason,
        )
        if value
    ).casefold()

    if any(
        term in searchable_text
        for term in DAILY_BRIEFING_OPPORTUNITY_TERMS
    ):
        return "opportunity"

    if (
        message.category == "promotion"
        and any(
            term in searchable_text
            for term in DAILY_BRIEFING_OFFER_TERMS
        )
    ):
        return "offer"

    return "important"


class EmailServiceError(Exception):
    pass


class InvalidEmailAccountDataError(EmailServiceError):
    pass


class InvalidEmailMessageDataError(EmailServiceError):
    pass


class EmailAccountNotFoundError(EmailServiceError):
    pass


class EmailMessageNotFoundError(EmailServiceError):
    pass


class DuplicateEmailAccountError(EmailServiceError):
    pass


class DuplicateEmailMessageError(EmailServiceError):
    pass


class InvalidEmailAccountStatusError(EmailServiceError):
    pass


class InvalidEmailMessageStatusError(EmailServiceError):
    pass


class InvalidEmailMessageCategoryError(EmailServiceError):
    pass


class InvalidEmailStateTransitionError(EmailServiceError):
    pass


@dataclass(slots=True)
class BulkEmailUpsertFailure:
    external_message_id: str | None
    error_message: str


@dataclass(slots=True)
class BulkEmailUpsertResult:
    inserted_count: int = 0
    updated_count: int = 0
    messages: list[EmailMessage] = field(default_factory=list)
    failures: list[BulkEmailUpsertFailure] = field(default_factory=list)

    @property
    def failed_count(self) -> int:
        return len(self.failures)

    @property
    def success_count(self) -> int:
        return self.inserted_count + self.updated_count


class EmailService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_account(
        self,
        *,
        provider: str,
        email_address: str,
        display_name: str | None = None,
        sync_metadata: dict[str, Any] | None = None,
        provider_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> EmailAccount:
        resolved_user_id = user_id or self.settings.default_user_id

        try:
            request = EmailAccountCreateRequest(
                provider=provider,
                email_address=email_address,
                display_name=display_name,
                sync_metadata=sync_metadata,
                provider_metadata=provider_metadata,
            )
        except ValidationError as error:
            raise InvalidEmailAccountDataError(
                f"Invalid email account data: {error}"
            ) from error

        account = EmailAccount(
            user_id=resolved_user_id,
            provider=request.provider,
            email_address=request.email_address,
            display_name=request.display_name,
            status="active",
            sync_metadata=dict(request.sync_metadata or {}),
            provider_metadata=dict(request.provider_metadata or {}),
        )

        try:
            self.db.add(account)
            self.db.commit()
            self.db.refresh(account)

            logger.info(
                "Email account created",
                extra={
                    "email_account_id": account.id,
                    "user_id": resolved_user_id,
                    "provider": account.provider,
                },
            )

            return account

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_account_error(error):
                raise DuplicateEmailAccountError(
                    "Email account already exists for this user and provider."
                ) from error

            raise InvalidEmailAccountDataError(
                "Email account could not be saved because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def update_account_sync_state(
        self,
        *,
        email_account_id: int,
        sync_metadata: dict[str, Any] | None = None,
        provider_metadata: dict[str, Any] | None = None,
        last_synced_at: datetime | None = None,
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if account.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email accounts cannot be synced."
            )

        if sync_metadata is not None:
            account.sync_metadata = dict(sync_metadata)

        if provider_metadata is not None:
            account.provider_metadata = dict(provider_metadata)

        account.last_synced_at = self._to_utc_naive(
            last_synced_at or datetime.now(UTC)
        )

        return self._commit_account(account)

    def update_account_connection_metadata(
        self,
        *,
        email_account_id: int,
        provider_metadata: dict[str, Any],
        status: str = "active",
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if status is not None:
            account.status = self._normalize_account_status(status)

        account.provider_metadata = dict(provider_metadata)

        if account.status != "archived":
            account.archived_at = None

        return self._commit_account(account)

    def get_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> EmailAccount | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(EmailAccount)
            .filter(
                EmailAccount.id == email_account_id,
                EmailAccount.user_id == resolved_user_id,
            )
            .first()
        )

    def list_accounts(
        self,
        *,
        provider: str | None = None,
        status: str | None = None,
        include_archived: bool = False,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[EmailAccount]:
        resolved_user_id = user_id or self.settings.default_user_id
        query = self.db.query(EmailAccount).filter(
            EmailAccount.user_id == resolved_user_id
        )

        if provider is not None:
            query = query.filter(
                EmailAccount.provider == provider.strip().lower()
            )

        if status is not None:
            normalized_status = self._normalize_account_status(status)
            query = query.filter(EmailAccount.status == normalized_status)
        elif not include_archived:
            query = query.filter(EmailAccount.status != "archived")

        return (
            query.order_by(
                EmailAccount.created_at.desc(),
                EmailAccount.id.desc(),
            )
            .limit(self._normalize_limit(limit, maximum=100))
            .all()
        )

    def pause_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if account.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email accounts cannot be paused."
            )

        account.status = "paused"
        account.archived_at = None

        return self._commit_account(account)

    def resume_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if account.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email accounts must be restored before resuming."
            )

        account.status = "active"
        account.archived_at = None

        return self._commit_account(account)

    def disconnect_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if account.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email accounts cannot be disconnected."
            )

        account.status = "disconnected"
        account.archived_at = None

        return self._commit_account(account)

    def archive_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        account.status = "archived"
        account.archived_at = self._utc_now()

        return self._commit_account(account)

    def restore_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> EmailAccount:
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        account.status = "active"
        account.archived_at = None

        return self._commit_account(account)

    def create_message(
        self,
        **kwargs,
    ) -> EmailMessage:
        if self._find_message(
            email_account_id=kwargs["email_account_id"],
            external_message_id=kwargs["external_message_id"],
            user_id=kwargs.get("user_id"),
        ):
            raise DuplicateEmailMessageError(
                "Email message already exists for this account."
            )

        return self._save_new_message(**kwargs)

    def upsert_message(
        self,
        **kwargs,
    ) -> EmailMessage:
        existing = self._find_message(
            email_account_id=kwargs["email_account_id"],
            external_message_id=kwargs["external_message_id"],
            user_id=kwargs.get("user_id"),
        )

        if existing is None:
            return self._save_new_message(**kwargs)

        return self.update_message(
            email_message_id=existing.id,
            user_id=kwargs.get("user_id"),
            thread_id=kwargs.get("thread_id"),
            subject=kwargs.get("subject"),
            sender_name=kwargs.get("sender_name"),
            sender_email=kwargs.get("sender_email"),
            received_at=kwargs.get("received_at"),
            category=kwargs.get("category"),
            category_confidence=kwargs.get("category_confidence"),
            status=kwargs.get("status"),
            importance_score=kwargs.get("importance_score"),
            importance_reason=kwargs.get("importance_reason"),
            is_action_required=kwargs.get("is_action_required"),
            action_due_at=kwargs.get("action_due_at"),
            summary=kwargs.get("summary"),
            snippet=kwargs.get("snippet"),
            email_url=kwargs.get("email_url"),
            has_attachments=kwargs.get("has_attachments"),
            attachment_count=kwargs.get("attachment_count"),
            provider_labels=kwargs.get("provider_labels"),
            email_metadata=kwargs.get("email_metadata"),
        )

    def bulk_upsert_messages(
        self,
        *,
        email_account_id: int,
        message_payloads: list[dict[str, Any]],
        user_id: int | None = None,
    ) -> BulkEmailUpsertResult:
        resolved_user_id = user_id or self.settings.default_user_id
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=resolved_user_id,
        )

        if account.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Cannot add messages to an archived email account."
            )

        result = BulkEmailUpsertResult()

        if not message_payloads:
            return result

        requests: list[EmailMessageCreateRequest] = []

        for payload in message_payloads:
            external_message_id = self._safe_external_message_id(payload)

            try:
                requests.append(
                    self._build_message_create_request(
                        email_account_id=email_account_id,
                        **payload,
                    )
                )
            except ValidationError as error:
                result.failures.append(
                    BulkEmailUpsertFailure(
                        external_message_id=external_message_id,
                        error_message=(
                            f"Invalid email message data: {error}"
                        ),
                    )
                )

        if not requests:
            return result

        existing_messages = self._find_messages_by_external_ids(
            email_account_id=email_account_id,
            external_message_ids=[
                request.external_message_id for request in requests
            ],
            user_id=resolved_user_id,
        )

        try:
            staged_messages: dict[str, EmailMessage] = {}

            for request in requests:
                message = (
                    staged_messages.get(request.external_message_id)
                    or existing_messages.get(request.external_message_id)
                )

                if message is None:
                    message = self._create_message_from_request(
                        request=request,
                        user_id=resolved_user_id,
                    )
                    self.db.add(message)
                    staged_messages[request.external_message_id] = message
                    result.inserted_count += 1
                else:
                    self._apply_message_request(
                        message=message,
                        request=request,
                    )
                    if request.external_message_id not in staged_messages:
                        result.updated_count += 1

                result.messages.append(message)

            self.db.commit()

            for message in result.messages:
                self.db.refresh(message)

            logger.info(
                "Email messages bulk upserted",
                extra={
                    "email_account_id": email_account_id,
                    "user_id": resolved_user_id,
                    "inserted_count": result.inserted_count,
                    "updated_count": result.updated_count,
                    "failed_count": result.failed_count,
                },
            )

            return result

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_message_error(error):
                raise DuplicateEmailMessageError(
                    "Email message already exists for this account."
                ) from error

            raise InvalidEmailMessageDataError(
                "Email messages could not be bulk upserted because a "
                "database constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def update_message(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
        thread_id: str | None = None,
        subject: str | None = None,
        sender_name: str | None = None,
        sender_email: str | None = None,
        received_at: datetime | None = None,
        category: str | None = None,
        category_confidence: float | None = None,
        status: str | None = None,
        importance_score: int | None = None,
        importance_reason: str | None = None,
        is_action_required: bool | None = None,
        action_due_at: datetime | None = None,
        summary: str | None = None,
        snippet: str | None = None,
        email_url: str | None = None,
        has_attachments: bool | None = None,
        attachment_count: int | None = None,
        provider_labels: list[str] | None = None,
        email_metadata: dict[str, Any] | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        updated_data = {
            "email_account_id": message.email_account_id,
            "external_message_id": message.external_message_id,
            "thread_id": thread_id if thread_id is not None else message.thread_id,
            "subject": subject if subject is not None else message.subject,
            "sender_name": (
                sender_name if sender_name is not None else message.sender_name
            ),
            "sender_email": (
                sender_email if sender_email is not None else message.sender_email
            ),
            "received_at": received_at or self._from_utc_naive(message.received_at),
            "category": category if category is not None else message.category,
            "category_confidence": (
                category_confidence
                if category_confidence is not None
                else message.category_confidence
            ),
            "status": status if status is not None else message.status,
            "importance_score": (
                importance_score
                if importance_score is not None
                else message.importance_score
            ),
            "importance_reason": (
                importance_reason
                if importance_reason is not None
                else message.importance_reason
            ),
            "is_action_required": (
                is_action_required
                if is_action_required is not None
                else message.is_action_required
            ),
            "action_due_at": (
                action_due_at
                if action_due_at is not None
                else self._from_utc_naive(message.action_due_at)
            ),
            "summary": summary if summary is not None else message.summary,
            "snippet": snippet if snippet is not None else message.snippet,
            "email_url": email_url if email_url is not None else message.email_url,
            "has_attachments": (
                has_attachments
                if has_attachments is not None
                else message.has_attachments
            ),
            "attachment_count": (
                attachment_count
                if attachment_count is not None
                else message.attachment_count
            ),
            "email_metadata": (
                email_metadata
                if email_metadata is not None
                else message.email_metadata
            ),
            "provider_labels": (
                provider_labels
                if provider_labels is not None
                else message.provider_labels
            ),
        }

        try:
            request = self._build_message_create_request(**updated_data)
        except ValidationError as error:
            raise InvalidEmailMessageDataError(
                f"Invalid email message data: {error}"
            ) from error

        self._apply_message_request(message=message, request=request)

        return self._commit_message(message)

    def _save_new_message(
        self,
        *,
        email_account_id: int,
        external_message_id: str,
        subject: str,
        sender_email: str,
        received_at: datetime,
        thread_id: str | None = None,
        sender_name: str | None = None,
        category: str = "other",
        category_confidence: float | None = None,
        status: str = "unread",
        importance_score: int = 0,
        importance_reason: str | None = None,
        is_action_required: bool = False,
        action_due_at: datetime | None = None,
        summary: str | None = None,
        snippet: str | None = None,
        email_url: str | None = None,
        has_attachments: bool = False,
        attachment_count: int = 0,
        provider_labels: list[str] | None = None,
        email_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> EmailMessage:
        resolved_user_id = user_id or self.settings.default_user_id
        account = self._get_required_account(
            email_account_id=email_account_id,
            user_id=resolved_user_id,
        )

        if account.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Cannot add messages to an archived email account."
            )

        try:
            request = self._build_message_create_request(
                email_account_id=email_account_id,
                external_message_id=external_message_id,
                thread_id=thread_id,
                subject=subject,
                sender_name=sender_name,
                sender_email=sender_email,
                received_at=received_at,
                category=category,
                category_confidence=category_confidence,
                status=status,
                importance_score=importance_score,
                importance_reason=importance_reason,
                is_action_required=is_action_required,
                action_due_at=action_due_at,
                summary=summary,
                snippet=snippet,
                email_url=email_url,
                has_attachments=has_attachments,
                attachment_count=attachment_count,
                provider_labels=provider_labels or [],
                email_metadata=email_metadata,
            )
        except ValidationError as error:
            raise InvalidEmailMessageDataError(
                f"Invalid email message data: {error}"
            ) from error

        message = self._create_message_from_request(
            request=request,
            user_id=resolved_user_id,
        )

        try:
            self.db.add(message)
            self.db.commit()
            self.db.refresh(message)

            logger.info(
                "Email message created",
                extra={
                    "email_message_id": message.id,
                    "email_account_id": email_account_id,
                    "user_id": resolved_user_id,
                    "category": message.category,
                    "importance_score": message.importance_score,
                },
            )

            return message

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_message_error(error):
                raise DuplicateEmailMessageError(
                    "Email message already exists for this account."
                ) from error

            raise InvalidEmailMessageDataError(
                "Email message could not be saved because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def get_message(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
    ) -> EmailMessage | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(EmailMessage)
            .filter(
                EmailMessage.id == email_message_id,
                EmailMessage.user_id == resolved_user_id,
            )
            .first()
        )

    def get_message_by_external_id(
        self,
        *,
        email_account_id: int,
        external_message_id: str,
        user_id: int | None = None,
    ) -> EmailMessage | None:
        return self._find_message(
            email_account_id=email_account_id,
            external_message_id=external_message_id,
            user_id=user_id,
        )

    def _build_message_create_request(
        self,
        **data,
    ) -> EmailMessageCreateRequest:
        return EmailMessageCreateRequest(**data)

    def _create_message_from_request(
        self,
        *,
        request: EmailMessageCreateRequest,
        user_id: int,
    ) -> EmailMessage:
        return EmailMessage(
            user_id=user_id,
            email_account_id=request.email_account_id,
            external_message_id=request.external_message_id,
            thread_id=request.thread_id,
            subject=request.subject,
            sender_name=request.sender_name,
            sender_email=request.sender_email,
            received_at=self._to_utc_naive(request.received_at),
            category=request.category,
            category_confidence=request.category_confidence,
            status=request.status,
            importance_score=request.importance_score,
            importance_reason=request.importance_reason,
            is_action_required=request.is_action_required,
            action_due_at=self._to_utc_naive(request.action_due_at),
            summary=request.summary,
            snippet=request.snippet,
            email_url=request.email_url,
            has_attachments=request.has_attachments,
            attachment_count=request.attachment_count,
            provider_labels=list(request.provider_labels or []),
            email_metadata=dict(request.email_metadata or {}),
        )

    def _apply_message_request(
        self,
        *,
        message: EmailMessage,
        request: EmailMessageCreateRequest,
    ) -> None:
        message.thread_id = request.thread_id
        message.subject = request.subject
        message.sender_name = request.sender_name
        message.sender_email = request.sender_email
        message.received_at = self._to_utc_naive(request.received_at)
        message.category = request.category
        message.category_confidence = request.category_confidence
        message.status = request.status
        if request.status != "archived":
            message.archived_at = None
        message.importance_score = request.importance_score
        message.importance_reason = request.importance_reason
        message.is_action_required = request.is_action_required
        message.action_due_at = self._to_utc_naive(request.action_due_at)
        message.summary = request.summary
        message.snippet = request.snippet
        message.email_url = request.email_url
        message.has_attachments = request.has_attachments
        message.attachment_count = request.attachment_count
        message.provider_labels = list(request.provider_labels or [])
        message.email_metadata = dict(request.email_metadata or {})

    def archive_messages_by_external_ids(
        self,
        *,
        email_account_id: int,
        external_message_ids: list[str],
        user_id: int | None = None,
    ) -> int:
        resolved_user_id = user_id or self.settings.default_user_id
        self._ensure_account_exists(
            email_account_id=email_account_id,
            user_id=resolved_user_id,
        )
        normalized_ids = list(
            dict.fromkeys(
                value.strip()
                for value in external_message_ids
                if isinstance(value, str) and value.strip()
            )
        )

        if not normalized_ids:
            return 0

        try:
            archived_count = (
                self.db.query(EmailMessage)
                .filter(
                    EmailMessage.user_id == resolved_user_id,
                    EmailMessage.email_account_id == email_account_id,
                    EmailMessage.external_message_id.in_(normalized_ids),
                    EmailMessage.status != "archived",
                )
                .update(
                    {
                        EmailMessage.status: "archived",
                        EmailMessage.archived_at: self._utc_now(),
                    },
                    synchronize_session=False,
                )
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        logger.info(
            "Provider-deleted email messages archived",
            extra={
                "email_account_id": email_account_id,
                "user_id": resolved_user_id,
                "archived_count": archived_count,
            },
        )
        return int(archived_count)

    def list_messages(
        self,
        *,
        email_account_id: int | None = None,
        category: str | None = None,
        status: str | None = None,
        min_importance_score: int | None = None,
        sender_email: str | None = None,
        received_after: datetime | None = None,
        received_before: datetime | None = None,
        include_archived: bool = False,
        limit: int = 50,
        user_id: int | None = None,
    ) -> list[EmailMessage]:
        resolved_user_id = user_id or self.settings.default_user_id
        query = self.db.query(EmailMessage).filter(
            EmailMessage.user_id == resolved_user_id
        )

        if email_account_id is not None:
            self._ensure_account_exists(
                email_account_id=email_account_id,
                user_id=resolved_user_id,
            )
            query = query.filter(
                EmailMessage.email_account_id == email_account_id
            )

        if category is not None:
            query = query.filter(
                EmailMessage.category == self._normalize_message_category(category)
            )

        if status is not None:
            query = query.filter(
                EmailMessage.status == self._normalize_message_status(status)
            )
        elif not include_archived:
            query = query.filter(EmailMessage.status != "archived")

        if min_importance_score is not None:
            query = query.filter(
                EmailMessage.importance_score
                >= self._normalize_score(min_importance_score)
            )

        normalized_sender_email = self._normalize_optional_email(sender_email)
        if normalized_sender_email is not None:
            query = query.filter(
                EmailMessage.sender_email == normalized_sender_email
            )

        if received_after is not None:
            query = query.filter(
                EmailMessage.received_at >= self._to_utc_naive(received_after)
            )

        if received_before is not None:
            query = query.filter(
                EmailMessage.received_at <= self._to_utc_naive(received_before)
            )

        return (
            query.order_by(
                EmailMessage.received_at.desc(),
                EmailMessage.id.desc(),
            )
            .limit(self._normalize_limit(limit, maximum=100))
            .all()
        )

    def delete_messages_for_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None = None,
    ) -> int:
        resolved_user_id = user_id or self.settings.default_user_id
        self._ensure_account_exists(
            email_account_id=email_account_id,
            user_id=resolved_user_id,
        )

        deleted_count = (
            self.db.query(EmailMessage)
            .filter(
                EmailMessage.email_account_id == email_account_id,
                EmailMessage.user_id == resolved_user_id,
            )
            .delete(synchronize_session=False)
        )

        try:
            self.db.commit()
            logger.info(
                "Email messages deleted for account",
                extra={
                    "email_account_id": email_account_id,
                    "user_id": resolved_user_id,
                    "deleted_count": deleted_count,
                },
            )
            return int(deleted_count)
        except Exception:
            self.db.rollback()
            raise

    def search_messages(
        self,
        *,
        query_text: str,
        email_account_id: int | None = None,
        categories: list[str] | None = None,
        min_importance_score: int | None = None,
        received_after: datetime | None = None,
        received_before: datetime | None = None,
        include_archived: bool = False,
        limit: int = 10,
        user_id: int | None = None,
    ) -> list[EmailMessage]:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_query = self._normalize_required_text(
            query_text,
            field_name="Email search query",
        )

        query = self.db.query(EmailMessage).filter(
            EmailMessage.user_id == resolved_user_id
        )

        if email_account_id is not None:
            self._ensure_account_exists(
                email_account_id=email_account_id,
                user_id=resolved_user_id,
            )
            query = query.filter(
                EmailMessage.email_account_id == email_account_id
            )

        if categories:
            normalized_categories = [
                self._normalize_message_category(category)
                for category in categories
            ]
            query = query.filter(
                EmailMessage.category.in_(normalized_categories)
            )

        if min_importance_score is not None:
            query = query.filter(
                EmailMessage.importance_score
                >= self._normalize_score(min_importance_score)
            )

        if received_after is not None:
            query = query.filter(
                EmailMessage.received_at >= self._to_utc_naive(received_after)
            )

        if received_before is not None:
            query = query.filter(
                EmailMessage.received_at <= self._to_utc_naive(received_before)
            )

        if not include_archived:
            query = query.filter(EmailMessage.status != "archived")

        search_pattern = f"%{normalized_query.casefold()}%"
        query = query.filter(
            or_(
                EmailMessage.subject.ilike(search_pattern),
                EmailMessage.sender_email.ilike(search_pattern),
                EmailMessage.sender_name.ilike(search_pattern),
                EmailMessage.summary.ilike(search_pattern),
                EmailMessage.snippet.ilike(search_pattern),
                EmailMessage.importance_reason.ilike(search_pattern),
                EmailMessage.thread_id.ilike(search_pattern),
            )
        )

        return (
            query.order_by(
                EmailMessage.importance_score.desc(),
                EmailMessage.received_at.desc(),
                EmailMessage.id.desc(),
            )
            .limit(self._normalize_limit(limit, maximum=50))
            .all()
        )

    def list_thread_messages(
        self,
        *,
        thread_id: str,
        email_account_id: int | None = None,
        include_archived: bool = False,
        user_id: int | None = None,
    ) -> list[EmailMessage]:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_thread_id = self._normalize_required_text(
            thread_id,
            field_name="Email thread_id",
        )

        query = self.db.query(EmailMessage).filter(
            EmailMessage.user_id == resolved_user_id,
            EmailMessage.thread_id == normalized_thread_id,
        )

        if email_account_id is not None:
            self._ensure_account_exists(
                email_account_id=email_account_id,
                user_id=resolved_user_id,
            )
            query = query.filter(
                EmailMessage.email_account_id == email_account_id
            )

        if not include_archived:
            query = query.filter(EmailMessage.status != "archived")

        return (
            query.order_by(
                EmailMessage.received_at.asc(),
                EmailMessage.id.asc(),
            )
            .all()
        )

    def get_latest_thread_message(
        self,
        *,
        thread_id: str,
        email_account_id: int | None = None,
        user_id: int | None = None,
    ) -> EmailMessage | None:
        messages = self.list_thread_messages(
            thread_id=thread_id,
            email_account_id=email_account_id,
            include_archived=False,
            user_id=user_id,
        )

        return messages[-1] if messages else None

    def count_thread_messages(
        self,
        *,
        thread_id: str,
        email_account_id: int | None = None,
        include_archived: bool = False,
        user_id: int | None = None,
    ) -> int:
        return len(
            self.list_thread_messages(
                thread_id=thread_id,
                email_account_id=email_account_id,
                include_archived=include_archived,
                user_id=user_id,
            )
        )

    def list_daily_briefing_messages(
        self,
        *,
        email_account_ids: list[int] | None = None,
        received_after: datetime | None = None,
        received_before: datetime | None = None,
        limit: int = 10,
        user_id: int | None = None,
    ) -> list[EmailMessage]:
        resolved_user_id = user_id or self.settings.default_user_id

        if email_account_ids is not None and not email_account_ids:
            return []

        opportunity_filters = [
            column.ilike(f"%{term}%")
            for term in DAILY_BRIEFING_OPPORTUNITY_TERMS
            for column in (
                EmailMessage.subject,
                EmailMessage.summary,
                EmailMessage.snippet,
                EmailMessage.importance_reason,
            )
        ]
        opportunity_match = or_(*opportunity_filters)
        offer_filters = [
            column.ilike(f"%{term}%")
            for term in DAILY_BRIEFING_OFFER_TERMS
            for column in (
                EmailMessage.subject,
                EmailMessage.summary,
                EmailMessage.snippet,
            )
        ]
        offer_match = and_(
            EmailMessage.category == "promotion",
            or_(*offer_filters),
        )

        query = (
            self.db.query(EmailMessage)
            .join(
                EmailAccount,
                EmailAccount.id == EmailMessage.email_account_id,
            )
            .filter(
                EmailMessage.user_id == resolved_user_id,
                EmailAccount.user_id == resolved_user_id,
                EmailAccount.status == "active",
                EmailMessage.status != "archived",
                EmailMessage.category != "spam",
                or_(
                    EmailMessage.is_action_required.is_(True),
                    and_(
                        EmailMessage.status == "unread",
                        or_(
                            EmailMessage.category == "important",
                            offer_match,
                            EmailMessage.importance_score >= 7,
                            opportunity_match,
                        ),
                    ),
                ),
            )
        )

        if email_account_ids is not None:
            normalized_account_ids = list(dict.fromkeys(email_account_ids))
            query = query.filter(
                EmailMessage.email_account_id.in_(normalized_account_ids)
            )

        if received_after is not None:
            query = query.filter(
                EmailMessage.received_at >= self._to_utc_naive(received_after)
            )

        if received_before is not None:
            query = query.filter(
                EmailMessage.received_at <= self._to_utc_naive(received_before)
            )

        normalized_limit = self._normalize_limit(limit, maximum=50)
        candidates = (
            query.order_by(
                EmailMessage.is_action_required.desc(),
                opportunity_match.desc(),
                offer_match.desc(),
                EmailMessage.importance_score.desc(),
                EmailMessage.action_due_at.asc().nullslast(),
                EmailMessage.received_at.desc(),
                EmailMessage.id.desc(),
            )
            .limit(DAILY_BRIEFING_CANDIDATE_LIMIT)
            .all()
        )
        from backend.app.services.opportunity_preference import (
            OpportunityPreferenceService,
        )

        ranked = OpportunityPreferenceService(
            db=self.db
        ).select_daily_briefing_messages(
            candidates,
            user_id=resolved_user_id,
        )
        return ranked[:normalized_limit]

    def count_unread(
        self,
        *,
        user_id: int | None = None,
    ) -> int:
        return self._count_messages(status="unread", user_id=user_id)

    def count_action_required(
        self,
        *,
        user_id: int | None = None,
    ) -> int:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(func.count(EmailMessage.id))
            .filter(
                EmailMessage.user_id == resolved_user_id,
                EmailMessage.status != "archived",
                EmailMessage.is_action_required.is_(True),
            )
            .scalar()
            or 0
        )

    def count_high_priority(
        self,
        *,
        min_importance_score: int = 7,
        user_id: int | None = None,
    ) -> int:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(func.count(EmailMessage.id))
            .filter(
                EmailMessage.user_id == resolved_user_id,
                EmailMessage.status != "archived",
                EmailMessage.importance_score
                >= self._normalize_score(min_importance_score),
            )
            .scalar()
            or 0
        )

    def count_by_category(
        self,
        *,
        category: str,
        user_id: int | None = None,
    ) -> int:
        return self._count_messages(
            category=self._normalize_message_category(category),
            user_id=user_id,
        )

    def get_email_stats(
        self,
        *,
        email_account_id: int | None = None,
        today_start: datetime | None = None,
        today_end: datetime | None = None,
        high_priority_min_score: int = 7,
        user_id: int | None = None,
    ) -> dict[str, Any]:
        resolved_user_id = user_id or self.settings.default_user_id

        if email_account_id is not None:
            self._ensure_account_exists(
                email_account_id=email_account_id,
                user_id=resolved_user_id,
            )

        base_filters = [EmailMessage.user_id == resolved_user_id]

        if email_account_id is not None:
            base_filters.append(
                EmailMessage.email_account_id == email_account_id
            )

        active_filters = [
            *base_filters,
            EmailMessage.status != "archived",
        ]

        total_count = (
            self.db.query(func.count(EmailMessage.id))
            .filter(*active_filters)
            .scalar()
            or 0
        )
        unread_count = (
            self.db.query(func.count(EmailMessage.id))
            .filter(*active_filters, EmailMessage.status == "unread")
            .scalar()
            or 0
        )
        action_required_count = (
            self.db.query(func.count(EmailMessage.id))
            .filter(
                *active_filters,
                EmailMessage.is_action_required.is_(True),
            )
            .scalar()
            or 0
        )
        high_priority_count = (
            self.db.query(func.count(EmailMessage.id))
            .filter(
                *active_filters,
                EmailMessage.importance_score
                >= self._normalize_score(high_priority_min_score),
            )
            .scalar()
            or 0
        )
        archived_count = (
            self.db.query(func.count(EmailMessage.id))
            .filter(*base_filters, EmailMessage.status == "archived")
            .scalar()
            or 0
        )

        today_filters = list(active_filters)

        if today_start is not None:
            today_filters.append(
                EmailMessage.received_at >= self._to_utc_naive(today_start)
            )

        if today_end is not None:
            today_filters.append(
                EmailMessage.received_at <= self._to_utc_naive(today_end)
            )

        today_count = (
            self.db.query(func.count(EmailMessage.id))
            .filter(*today_filters)
            .scalar()
            or 0
        )

        category_rows = (
            self.db.query(
                EmailMessage.category,
                func.count(EmailMessage.id),
            )
            .filter(*active_filters)
            .group_by(EmailMessage.category)
            .all()
        )

        return {
            "user_id": resolved_user_id,
            "email_account_id": email_account_id,
            "total_count": int(total_count),
            "unread_count": int(unread_count),
            "action_required_count": int(action_required_count),
            "high_priority_count": int(high_priority_count),
            "today_count": int(today_count),
            "archived_count": int(archived_count),
            "by_category": [
                {
                    "category": category,
                    "count": int(count),
                }
                for category, count in category_rows
            ],
        }

    def mark_message_read(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        if message.status != "archived":
            message.status = "read"

        return self._commit_message(message)

    def mark_message_unread(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        if message.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email messages must be restored before marking unread."
            )

        message.status = "unread"

        return self._commit_message(message)

    def archive_message(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        message.status = "archived"
        message.archived_at = self._utc_now()

        return self._commit_message(message)

    def restore_message(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        message.status = "unread"
        message.archived_at = None

        return self._commit_message(message)

    def mark_message_important(
        self,
        *,
        email_message_id: int,
        importance_reason: str | None = None,
        user_id: int | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        if message.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email messages must be restored before marking important."
            )

        message.category = "important"
        message.importance_score = max(message.importance_score, 8)

        normalized_reason = self._normalize_optional_text(importance_reason)
        if normalized_reason is not None:
            message.importance_reason = normalized_reason

        return self._commit_message(message)

    def mark_message_other(
        self,
        *,
        email_message_id: int,
        user_id: int | None = None,
    ) -> EmailMessage:
        message = self._get_required_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        if message.status == "archived":
            raise InvalidEmailStateTransitionError(
                "Archived email messages must be restored before changing category."
            )

        message.category = "other"
        message.importance_score = min(message.importance_score, 5)
        message.is_action_required = False
        message.action_due_at = None

        return self._commit_message(message)

    def _find_message(
        self,
        *,
        email_account_id: int,
        external_message_id: str,
        user_id: int | None,
    ) -> EmailMessage | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(EmailMessage)
            .filter(
                EmailMessage.user_id == resolved_user_id,
                EmailMessage.email_account_id == email_account_id,
                EmailMessage.external_message_id == external_message_id,
            )
            .first()
        )

    def _find_messages_by_external_ids(
        self,
        *,
        email_account_id: int,
        external_message_ids: list[str],
        user_id: int | None,
    ) -> dict[str, EmailMessage]:
        if not external_message_ids:
            return {}

        resolved_user_id = user_id or self.settings.default_user_id

        messages = (
            self.db.query(EmailMessage)
            .filter(
                EmailMessage.user_id == resolved_user_id,
                EmailMessage.email_account_id == email_account_id,
                EmailMessage.external_message_id.in_(
                    list(dict.fromkeys(external_message_ids))
                ),
            )
            .all()
        )

        return {
            message.external_message_id: message
            for message in messages
        }

    def _safe_external_message_id(
        self,
        payload: dict[str, Any],
    ) -> str | None:
        value = payload.get("external_message_id")

        if value is None:
            return None

        normalized = str(value).strip()
        return normalized or None

    def _count_messages(
        self,
        *,
        status: str | None = None,
        category: str | None = None,
        user_id: int | None = None,
    ) -> int:
        resolved_user_id = user_id or self.settings.default_user_id
        query = self.db.query(func.count(EmailMessage.id)).filter(
            EmailMessage.user_id == resolved_user_id,
            EmailMessage.status != "archived",
        )

        if status is not None:
            query = query.filter(
                EmailMessage.status == self._normalize_message_status(status)
            )

        if category is not None:
            query = query.filter(
                EmailMessage.category == self._normalize_message_category(category)
            )

        return query.scalar() or 0

    def _get_required_account(
        self,
        *,
        email_account_id: int,
        user_id: int | None,
    ) -> EmailAccount:
        account = self.get_account(
            email_account_id=email_account_id,
            user_id=user_id,
        )

        if account is None:
            raise EmailAccountNotFoundError(
                f"Email account not found: {email_account_id}"
            )

        return account

    def _ensure_account_exists(
        self,
        *,
        email_account_id: int,
        user_id: int,
    ) -> None:
        if (
            self.get_account(
                email_account_id=email_account_id,
                user_id=user_id,
            )
            is None
        ):
            raise EmailAccountNotFoundError(
                f"Email account not found: {email_account_id}"
            )

    def _get_required_message(
        self,
        *,
        email_message_id: int,
        user_id: int | None,
    ) -> EmailMessage:
        message = self.get_message(
            email_message_id=email_message_id,
            user_id=user_id,
        )

        if message is None:
            raise EmailMessageNotFoundError(
                f"Email message not found: {email_message_id}"
            )

        return message

    def _commit_account(
        self,
        account: EmailAccount,
    ) -> EmailAccount:
        try:
            self.db.commit()
            self.db.refresh(account)

            logger.info(
                "Email account updated",
                extra={
                    "email_account_id": account.id,
                    "status": account.status,
                },
            )

            return account

        except IntegrityError as error:
            self.db.rollback()
            raise InvalidEmailAccountDataError(
                "Email account could not be updated because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def _commit_message(
        self,
        message: EmailMessage,
    ) -> EmailMessage:
        try:
            self.db.commit()
            self.db.refresh(message)

            logger.info(
                "Email message updated",
                extra={
                    "email_message_id": message.id,
                    "status": message.status,
                    "category": message.category,
                    "importance_score": message.importance_score,
                },
            )

            return message

        except IntegrityError as error:
            self.db.rollback()
            raise InvalidEmailMessageDataError(
                "Email message could not be updated because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def _normalize_account_status(
        self,
        value: str,
    ) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_EMAIL_ACCOUNT_STATUSES:
            raise InvalidEmailAccountStatusError(
                f"Invalid email account status: {value}"
            )

        return normalized

    def _normalize_message_status(
        self,
        value: str,
    ) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_EMAIL_MESSAGE_STATUSES:
            raise InvalidEmailMessageStatusError(
                f"Invalid email message status: {value}"
            )

        return normalized

    def _normalize_message_category(
        self,
        value: str,
    ) -> str:
        normalized = value.strip().lower()

        if normalized not in VALID_EMAIL_MESSAGE_CATEGORIES:
            raise InvalidEmailMessageCategoryError(
                f"Invalid email message category: {value}"
            )

        return normalized

    def _normalize_score(
        self,
        value: int,
    ) -> int:
        if value < 0:
            return 0

        if value > 10:
            return 10

        return value

    def _normalize_limit(
        self,
        value: int,
        *,
        maximum: int,
    ) -> int:
        if value < 1:
            return 1

        if value > maximum:
            return maximum

        return value

    def _normalize_required_text(
        self,
        value: str,
        *,
        field_name: str,
    ) -> str:
        normalized = " ".join(value.split())

        if not normalized:
            raise InvalidEmailMessageDataError(
                f"{field_name} cannot be empty."
            )

        return normalized

    def _normalize_optional_text(
        self,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = " ".join(value.split())
        return normalized or None

    def _normalize_optional_email(
        self,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = value.strip().lower()
        return normalized or None

    def _to_utc_naive(
        self,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise InvalidEmailMessageDataError(
                "Email datetimes must be timezone-aware."
            )

        return value.astimezone(UTC).replace(tzinfo=None)

    def _from_utc_naive(
        self,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is not None:
            return value

        return value.replace(tzinfo=UTC)

    def _utc_now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)

    def _is_duplicate_account_error(
        self,
        error: IntegrityError,
    ) -> bool:
        message = str(error.orig).lower()

        return (
            "uq_email_accounts_user_provider_address" in message
            or (
                "unique constraint failed" in message
                and "email_accounts.user_id" in message
                and "email_accounts.provider" in message
                and "email_accounts.email_address" in message
            )
        )

    def _is_duplicate_message_error(
        self,
        error: IntegrityError,
    ) -> bool:
        message = str(error.orig).lower()

        return (
            "uq_email_messages_user_account_external_id" in message
            or (
                "unique constraint failed" in message
                and "email_messages.user_id" in message
                and "email_messages.email_account_id" in message
                and "email_messages.external_message_id" in message
            )
        )
