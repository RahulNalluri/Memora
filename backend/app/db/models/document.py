from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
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


def default_keywords() -> list[str]:
    return []


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_documents_status",
        ),
        CheckConstraint(
            "document_type IN "
            "('identity', 'income_certificate', 'certificate', 'resume', "
            "'bill', 'medical', 'education', 'legal', 'other')",
            name="ck_documents_type",
        ),
        CheckConstraint(
            "processing_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_documents_processing_status",
        ),
        CheckConstraint(
            "sensitivity IN ('low', 'medium', 'high', 'restricted')",
            name="ck_documents_sensitivity",
        ),
        CheckConstraint(
            "storage_provider IN ('local', 's3', 'google_drive', 'other')",
            name="ck_documents_storage_provider",
        ),
        CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_documents_title_not_empty",
        ),
        CheckConstraint(
            "length(trim(file_name)) > 0",
            name="ck_documents_file_name_not_empty",
        ),
        CheckConstraint(
            "length(trim(file_path)) > 0",
            name="ck_documents_file_path_not_empty",
        ),
        CheckConstraint(
            "length(trim(mime_type)) > 0",
            name="ck_documents_mime_type_not_empty",
        ),
        CheckConstraint(
            "length(trim(checksum)) > 0",
            name="ck_documents_checksum_not_empty",
        ),
        CheckConstraint(
            "file_size >= 0",
            name="ck_documents_file_size",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_documents_version",
        ),
        CheckConstraint(
            "(status = 'active' AND archived_at IS NULL) OR "
            "(status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_documents_archive_state",
        ),
        CheckConstraint(
            "(processing_status != 'failed' AND extraction_error IS NULL) OR "
            "(processing_status = 'failed' AND extraction_error IS NOT NULL)",
            name="ck_documents_processing_error_state",
        ),
        CheckConstraint(
            "expires_at IS NULL OR issued_at IS NULL OR expires_at >= issued_at",
            name="ck_documents_expiry_after_issue",
        ),
        UniqueConstraint(
            "user_id",
            "checksum",
            name="uq_documents_user_checksum",
        ),
        Index(
            "ix_documents_user_status_type",
            "user_id",
            "status",
            "document_type",
        ),
        Index(
            "ix_documents_user_owner",
            "user_id",
            "normalized_owner_name",
        ),
        Index(
            "ix_documents_user_title",
            "user_id",
            "normalized_title",
        ),
        Index(
            "ix_documents_user_processing",
            "user_id",
            "processing_status",
        ),
        Index(
            "ix_documents_user_expiry",
            "user_id",
            "expires_at",
        ),
        Index(
            "ix_documents_user_sensitivity",
            "user_id",
            "sensitivity",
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

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    normalized_title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    document_type: Mapped[str] = mapped_column(
        String(60),
        default="other",
        nullable=False,
        index=True,
    )

    owner_name: Mapped[str | None] = mapped_column(
        String(255),
        index=True,
    )
    normalized_owner_name: Mapped[str | None] = mapped_column(
        String(255),
        index=True,
    )

    file_name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    file_extension: Mapped[str | None] = mapped_column(
        String(30),
        index=True,
    )
    file_path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    mime_type: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    file_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    checksum: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        index=True,
    )

    storage_provider: Mapped[str] = mapped_column(
        String(40),
        default="local",
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(40),
        default="active",
        nullable=False,
        index=True,
    )
    processing_status: Mapped[str] = mapped_column(
        String(40),
        default="pending",
        nullable=False,
        index=True,
    )
    extraction_error: Mapped[str | None] = mapped_column(
        Text,
    )

    sensitivity: Mapped[str] = mapped_column(
        String(40),
        default="medium",
        nullable=False,
        index=True,
    )

    summary: Mapped[str | None] = mapped_column(
        Text,
    )
    extracted_text: Mapped[str | None] = mapped_column(
        Text,
    )
    keywords: Mapped[list[str]] = mapped_column(
        JSON,
        default=default_keywords,
        nullable=False,
    )

    issued_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        index=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        index=True,
    )
    document_date: Mapped[datetime | None] = mapped_column(
        DateTime,
        index=True,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )
    parent_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"),
        index=True,
    )

    vector_document_id: Mapped[str | None] = mapped_column(
        String(255),
        index=True,
    )

    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        index=True,
    )
    source_memory_id: Mapped[int | None] = mapped_column(
        ForeignKey("memories.id", ondelete="SET NULL"),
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

    document_metadata: Mapped[dict | None] = mapped_column(
        JSON,
    )

    user = relationship(
        "User",
        back_populates="documents",
    )
    parent_document = relationship(
        "Document",
        remote_side=[id],
        back_populates="document_versions",
    )
    document_versions = relationship(
        "Document",
        back_populates="parent_document",
    )
    chunks = relationship(
        "DocumentChunk",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentChunk.chunk_index",
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint(
            "length(trim(chunk_text)) > 0",
            name="ck_document_chunks_text_not_empty",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_index",
        ),
        CheckConstraint(
            "chunk_size > 0",
            name="ck_document_chunks_size",
        ),
        UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_document_chunks_document_index",
        ),
        UniqueConstraint(
            "vector_chunk_id",
            name="uq_document_chunks_vector_chunk_id",
        ),
        Index(
            "ix_document_chunks_user_document",
            "user_id",
            "document_id",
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
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    chunk_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    chunk_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    vector_chunk_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )
    chunk_metadata: Mapped[dict | None] = mapped_column(
        JSON,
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

    user = relationship(
        "User",
        back_populates="document_chunks",
    )
    document = relationship(
        "Document",
        back_populates="chunks",
    )
