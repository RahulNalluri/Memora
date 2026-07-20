from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class EmailAccount(Base):
    __tablename__ = "email_accounts"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('gmail', 'outlook', 'yahoo', 'imap', 'manual', 'other')",
            name="ck_email_accounts_provider",
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'disconnected', 'archived')",
            name="ck_email_accounts_status",
        ),
        CheckConstraint(
            "length(trim(email_address)) > 0",
            name="ck_email_accounts_email_not_empty",
        ),
        CheckConstraint(
            "(status != 'archived' AND archived_at IS NULL) OR "
            "(status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_email_accounts_archive_state",
        ),
        UniqueConstraint(
            "user_id",
            "provider",
            "email_address",
            name="uq_email_accounts_user_provider_address",
        ),
        Index(
            "ix_email_accounts_user_status",
            "user_id",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    provider: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
    )
    email_address: Mapped[str] = mapped_column(
        String(320),
        nullable=False,
        index=True,
    )
    display_name: Mapped[str | None] = mapped_column(
        String(255),
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="active",
        nullable=False,
        index=True,
    )

    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime,
    )

    sync_metadata: Mapped[dict | None] = mapped_column(JSON)
    provider_metadata: Mapped[dict | None] = mapped_column(JSON)

    user = relationship(
        "User",
        back_populates="email_accounts",
    )
    email_messages = relationship(
        "EmailMessage",
        back_populates="email_account",
        cascade="all, delete-orphan",
    )
    daily_briefing_preferences = relationship(
        "DailyBriefingPreference",
        secondary="daily_briefing_email_accounts",
        back_populates="selected_email_accounts",
        passive_deletes=True,
    )


class EmailMessage(Base):
    __tablename__ = "email_messages"
    __table_args__ = (
        CheckConstraint(
            "category IN "
            "('important', 'personal', 'work', 'newsletter', 'promotion', 'spam', 'other')",
            name="ck_email_messages_category",
        ),
        CheckConstraint(
            "status IN ('unread', 'read', 'archived')",
            name="ck_email_messages_status",
        ),
        CheckConstraint(
            "importance_score >= 0 AND importance_score <= 10",
            name="ck_email_messages_importance_score",
        ),
        CheckConstraint(
            "category_confidence IS NULL OR "
            "(category_confidence >= 0 AND category_confidence <= 1)",
            name="ck_email_messages_category_confidence",
        ),
        CheckConstraint(
            "attachment_count >= 0",
            name="ck_email_messages_attachment_count",
        ),
        CheckConstraint(
            "attachment_count = 0 OR has_attachments = 1",
            name="ck_email_messages_attachment_state",
        ),
        CheckConstraint(
            "is_action_required = 0 OR importance_reason IS NOT NULL",
            name="ck_email_messages_action_reason",
        ),
        CheckConstraint(
            "(status != 'archived' AND archived_at IS NULL) OR "
            "(status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_email_messages_archive_state",
        ),
        CheckConstraint(
            "length(trim(external_message_id)) > 0",
            name="ck_email_messages_external_id_not_empty",
        ),
        CheckConstraint(
            "length(trim(subject)) > 0",
            name="ck_email_messages_subject_not_empty",
        ),
        UniqueConstraint(
            "user_id",
            "email_account_id",
            "external_message_id",
            name="uq_email_messages_user_account_external_id",
        ),
        Index(
            "ix_email_messages_user_received",
            "user_id",
            "received_at",
        ),
        Index(
            "ix_email_messages_daily_briefing",
            "user_id",
            "status",
            "category",
            "importance_score",
            "received_at",
        ),
        Index(
            "ix_email_messages_account_received",
            "email_account_id",
            "received_at",
        ),
        Index(
            "ix_email_messages_user_action_required",
            "user_id",
            "is_action_required",
            "action_due_at",
        ),
        Index(
            "ix_email_messages_user_unread_important",
            "user_id",
            "status",
            "importance_score",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    email_account_id: Mapped[int] = mapped_column(
        ForeignKey("email_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    external_message_id: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
    )
    thread_id: Mapped[str | None] = mapped_column(
        String(512),
        index=True,
    )
    subject: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    sender_name: Mapped[str | None] = mapped_column(
        String(255),
    )
    sender_email: Mapped[str] = mapped_column(
        String(320),
        nullable=False,
        index=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        index=True,
    )

    category: Mapped[str] = mapped_column(
        String(40),
        default="other",
        nullable=False,
        index=True,
    )
    category_confidence: Mapped[float | None] = mapped_column(
        Float,
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="unread",
        nullable=False,
        index=True,
    )
    importance_score: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        index=True,
    )
    importance_reason: Mapped[str | None] = mapped_column(
        String(500),
    )

    is_action_required: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        index=True,
    )
    action_due_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        index=True,
    )

    summary: Mapped[str | None] = mapped_column(Text)
    snippet: Mapped[str | None] = mapped_column(Text)
    email_url: Mapped[str | None] = mapped_column(String(2000))

    has_attachments: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    attachment_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    provider_labels: Mapped[list[str] | None] = mapped_column(JSON)
    email_metadata: Mapped[dict | None] = mapped_column(JSON)

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime,
    )

    user = relationship(
        "User",
        back_populates="email_messages",
    )
    email_account = relationship(
        "EmailAccount",
        back_populates="email_messages",
    )
