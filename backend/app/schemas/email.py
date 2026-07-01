from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class EmailAccountProvider(StrEnum):
    GMAIL = "gmail"
    OUTLOOK = "outlook"
    YAHOO = "yahoo"
    IMAP = "imap"
    MANUAL = "manual"
    OTHER = "other"


class EmailAccountStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    DISCONNECTED = "disconnected"
    ARCHIVED = "archived"


class EmailMessageCategory(StrEnum):
    IMPORTANT = "important"
    PERSONAL = "personal"
    WORK = "work"
    NEWSLETTER = "newsletter"
    PROMOTION = "promotion"
    SPAM = "spam"
    OTHER = "other"


class EmailMessageStatus(StrEnum):
    UNREAD = "unread"
    READ = "read"
    ARCHIVED = "archived"


class EmailStatsByCategoryRead(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    category: EmailMessageCategory
    count: int = Field(ge=0)


class EmailStatsRead(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    user_id: int = Field(gt=0)
    email_account_id: int | None = Field(default=None, gt=0)
    total_count: int = Field(ge=0)
    unread_count: int = Field(ge=0)
    action_required_count: int = Field(ge=0)
    high_priority_count: int = Field(ge=0)
    today_count: int = Field(ge=0)
    archived_count: int = Field(ge=0)
    by_category: list[EmailStatsByCategoryRead] = Field(default_factory=list)


class EmailAccountAction(StrEnum):
    PAUSE = "pause"
    RESUME = "resume"
    DISCONNECT = "disconnect"
    ARCHIVE = "archive"
    RESTORE = "restore"


class EmailMessageAction(StrEnum):
    MARK_READ = "mark_read"
    MARK_UNREAD = "mark_unread"
    ARCHIVE = "archive"
    RESTORE = "restore"
    MARK_IMPORTANT = "mark_important"
    MARK_OTHER = "mark_other"


class EmailMetadataValidatorMixin:
    @classmethod
    def reject_sensitive_keys(cls, value: dict[str, Any]) -> None:
        sensitive_fragments = {
            "password",
            "token",
            "secret",
            "api_key",
            "apikey",
            "refresh",
            "access",
            "credential",
        }

        for key in value:
            normalized_key = str(key).strip().lower()

            if any(fragment in normalized_key for fragment in sensitive_fragments):
                raise ValueError(
                    "Email metadata cannot contain credentials or tokens."
                )


class EmailAccountBase(BaseModel, EmailMetadataValidatorMixin):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    provider: EmailAccountProvider
    email_address: str = Field(min_length=3, max_length=320)
    display_name: str | None = Field(default=None, max_length=255)
    sync_metadata: dict[str, Any] | None = None
    provider_metadata: dict[str, Any] | None = None

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_provider(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("email_address")
    @classmethod
    def normalize_email_address(cls, value: str) -> str:
        email_address = value.strip().lower()

        if not email_address:
            raise ValueError("Email account address cannot be empty.")

        local_part, separator, domain = email_address.partition("@")

        if (
            not separator
            or not local_part
            or not domain
            or "." not in domain
            or " " in email_address
        ):
            raise ValueError("Email account address is invalid.")

        return email_address

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None

        display_name = " ".join(value.split())
        return display_name or None

    @field_validator("sync_metadata", "provider_metadata")
    @classmethod
    def reject_sensitive_account_metadata(
        cls,
        value: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if value is None:
            return None

        cls.reject_sensitive_keys(value)
        return value


class EmailAccountCreateRequest(EmailAccountBase):
    pass


class EmailAccountRead(EmailAccountBase):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    status: EmailAccountStatus
    last_synced_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_account_archive_state(self) -> Self:
        status = EmailAccountStatus(self.status)

        if status != EmailAccountStatus.ARCHIVED and self.archived_at is not None:
            raise ValueError(
                "Only archived email accounts can define archived_at."
            )

        if status == EmailAccountStatus.ARCHIVED and self.archived_at is None:
            raise ValueError(
                "Archived email accounts require archived_at."
            )

        return self


class EmailAccountListQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    provider: EmailAccountProvider | None = None
    status: EmailAccountStatus | None = None
    include_archived: bool = False
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("provider", "status", mode="before")
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value


class EmailAccountUpdateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    action: EmailAccountAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value


class EmailMessageBase(BaseModel, EmailMetadataValidatorMixin):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    external_message_id: str = Field(min_length=1, max_length=512)
    thread_id: str | None = Field(default=None, max_length=512)
    subject: str = Field(min_length=1, max_length=500)
    sender_name: str | None = Field(default=None, max_length=255)
    sender_email: str = Field(min_length=3, max_length=320)
    received_at: datetime

    category: EmailMessageCategory = EmailMessageCategory.OTHER
    category_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    status: EmailMessageStatus = EmailMessageStatus.UNREAD
    importance_score: int = Field(default=0, ge=0, le=10)
    importance_reason: str | None = Field(default=None, max_length=500)

    is_action_required: bool = False
    action_due_at: datetime | None = None

    summary: str | None = Field(default=None, max_length=2000)
    snippet: str | None = Field(default=None, max_length=1000)
    email_url: str | None = Field(default=None, max_length=2000)

    has_attachments: bool = False
    attachment_count: int = Field(default=0, ge=0)
    provider_labels: list[str] = Field(default_factory=list, max_length=100)

    email_metadata: dict[str, Any] | None = None

    @field_validator("external_message_id", "subject")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        cleaned_value = " ".join(value.split())

        if not cleaned_value:
            raise ValueError("Email message text cannot be empty.")

        return cleaned_value

    @field_validator(
        "thread_id",
        "sender_name",
        "summary",
        "snippet",
        "importance_reason",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        cleaned_value = " ".join(value.split())
        return cleaned_value or None

    @field_validator("sender_email")
    @classmethod
    def normalize_sender_email(cls, value: str) -> str:
        sender_email = value.strip().lower()

        local_part, separator, domain = sender_email.partition("@")

        if (
            not separator
            or not local_part
            or not domain
            or "." not in domain
            or " " in sender_email
        ):
            raise ValueError("Email sender address is invalid.")

        return sender_email

    @field_validator("received_at", "action_due_at")
    @classmethod
    def validate_timezone_aware_datetime(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Email datetimes must be timezone-aware.")

        return value

    @field_validator("category", "status", mode="before")
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("email_url")
    @classmethod
    def normalize_email_url(cls, value: str | None) -> str | None:
        if value is None:
            return None

        email_url = value.strip()

        if not email_url:
            return None

        if not (
            email_url.startswith("https://")
            or email_url.startswith("http://")
            or email_url.startswith("mailto:")
        ):
            raise ValueError(
                "Email URL must start with http://, https://, or mailto:."
            )

        return email_url

    @field_validator("email_metadata")
    @classmethod
    def reject_sensitive_message_metadata(
        cls,
        value: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if value is None:
            return None

        cls.reject_sensitive_keys(value)
        return value

    @field_validator("provider_labels")
    @classmethod
    def normalize_provider_labels(cls, values: list[str]) -> list[str]:
        normalized_labels = []

        for value in values:
            label = value.strip()

            if not label:
                continue

            if label not in normalized_labels:
                normalized_labels.append(label)

        return normalized_labels

    @model_validator(mode="after")
    def validate_message_state(self) -> Self:
        if self.attachment_count > 0 and not self.has_attachments:
            raise ValueError(
                "has_attachments must be true when attachment_count is greater than zero."
            )

        if self.is_action_required and not self.importance_reason:
            raise ValueError(
                "Action-required emails must include an importance_reason."
            )

        return self


class EmailMessageCreateRequest(EmailMessageBase):
    email_account_id: int = Field(gt=0)


class EmailMessageRead(EmailMessageBase):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    email_account_id: int = Field(gt=0)
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def validate_message_archive_state(self) -> Self:
        status = EmailMessageStatus(self.status)

        if status != EmailMessageStatus.ARCHIVED and self.archived_at is not None:
            raise ValueError(
                "Only archived email messages can define archived_at."
            )

        if status == EmailMessageStatus.ARCHIVED and self.archived_at is None:
            raise ValueError(
                "Archived email messages require archived_at."
            )

        return self


class EmailMessageListQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    email_account_id: int | None = Field(default=None, gt=0)
    category: EmailMessageCategory | None = None
    status: EmailMessageStatus | None = None
    min_importance_score: int | None = Field(default=None, ge=0, le=10)
    sender_email: str | None = Field(default=None, max_length=320)
    received_after: datetime | None = None
    received_before: datetime | None = None
    include_archived: bool = False
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator("category", "status", mode="before")
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("sender_email")
    @classmethod
    def normalize_sender_email(cls, value: str | None) -> str | None:
        if value is None:
            return None

        sender_email = value.strip().lower()
        return sender_email or None

    @field_validator("received_after", "received_before")
    @classmethod
    def validate_timezone_aware_filter(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Email date filters must be timezone-aware.")

        return value

    @model_validator(mode="after")
    def validate_received_range(self) -> Self:
        if (
            self.received_after is not None
            and self.received_before is not None
            and self.received_before < self.received_after
        ):
            raise ValueError(
                "received_before cannot be earlier than received_after."
            )

        return self


class EmailMessageSearchQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    query: str = Field(min_length=1, max_length=500)
    email_account_id: int | None = Field(default=None, gt=0)
    categories: list[EmailMessageCategory] = Field(default_factory=list)
    min_importance_score: int | None = Field(default=None, ge=0, le=10)
    received_after: datetime | None = None
    received_before: datetime | None = None
    include_archived: bool = False
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        query = " ".join(value.split())

        if not query:
            raise ValueError("Email search query cannot be empty.")

        return query

    @field_validator("categories", mode="before")
    @classmethod
    def normalize_categories(cls, values):
        if values is None:
            return []

        return values

    @field_validator("categories")
    @classmethod
    def deduplicate_categories(
        cls,
        values: list[EmailMessageCategory],
    ) -> list[EmailMessageCategory]:
        return list(dict.fromkeys(values))

    @field_validator("received_after", "received_before")
    @classmethod
    def validate_timezone_aware_filter(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Email date filters must be timezone-aware.")

        return value

    @model_validator(mode="after")
    def validate_received_range(self) -> Self:
        if (
            self.received_after is not None
            and self.received_before is not None
            and self.received_before < self.received_after
        ):
            raise ValueError(
                "received_before cannot be earlier than received_after."
            )

        return self


class EmailMessageUpdateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    action: EmailMessageAction
    importance_reason: str | None = Field(default=None, max_length=500)

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("importance_reason")
    @classmethod
    def normalize_importance_reason(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        reason = " ".join(value.split())
        return reason or None

class EmailSyncRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    since: datetime | None = None
    page_size: int = Field(default=100, ge=1, le=500)
    max_pages: int = Field(default=10, ge=1, le=100)
    max_retries: int = Field(default=3, ge=0, le=5)
    force_full_sync: bool = False

    @field_validator("since")
    @classmethod
    def validate_since_is_timezone_aware(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("since must be timezone-aware.")

        return value


class EmailSyncFailureRead(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    external_message_id: str | None = None
    error_message: str


class EmailSyncResponse(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    email_account_id: int
    user_id: int
    started_at: datetime
    finished_at: datetime | None = None

    total_messages: int
    inserted_count: int
    updated_count: int
    skipped_count: int
    failed_count: int
    deleted_count: int
    page_count: int
    retry_count: int

    next_page_token: str | None = None
    has_more_pages: bool = False
    completed_successfully: bool

    failures: list[EmailSyncFailureRead] = Field(default_factory=list)
