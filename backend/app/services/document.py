from __future__ import annotations

import logging
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import case, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Document, Memory, Message
from backend.app.schemas.document import (
    DocumentCreateRequest,
    DocumentSearchQuery,
    DocumentUpdateRequest,
)

logger = logging.getLogger(__name__)


class DocumentServiceError(Exception):
    pass


class InvalidDocumentDataError(DocumentServiceError):
    pass


class DocumentNotFoundError(DocumentServiceError):
    pass


class DuplicateDocumentError(DocumentServiceError):
    pass


class DocumentSourceNotFoundError(DocumentServiceError):
    pass


class InvalidDocumentStateTransitionError(DocumentServiceError):
    pass


class DocumentService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_document(
        self,
        *,
        title: str,
        document_type: str = "other",
        owner_name: str | None = None,
        file_name: str,
        file_extension: str | None = None,
        file_path: str,
        mime_type: str,
        file_size: int,
        checksum: str,
        storage_provider: str = "local",
        sensitivity: str = "medium",
        processing_status: str = "pending",
        extraction_error: str | None = None,
        summary: str | None = None,
        extracted_text: str | None = None,
        keywords: list[str] | None = None,
        issued_at: datetime | None = None,
        expires_at: datetime | None = None,
        document_date: datetime | None = None,
        version: int = 1,
        parent_document_id: int | None = None,
        vector_document_id: str | None = None,
        source_message_id: int | None = None,
        source_memory_id: int | None = None,
        document_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> Document:
        resolved_user_id = user_id or self.settings.default_user_id

        try:
            request = DocumentCreateRequest(
                title=title,
                document_type=document_type,
                owner_name=owner_name,
                file_name=file_name,
                file_extension=file_extension,
                file_path=file_path,
                mime_type=mime_type,
                file_size=file_size,
                checksum=checksum,
                storage_provider=storage_provider,
                sensitivity=sensitivity,
                processing_status=processing_status,
                extraction_error=extraction_error,
                summary=summary,
                extracted_text=extracted_text,
                keywords=keywords or [],
                issued_at=issued_at,
                expires_at=expires_at,
                document_date=document_date,
                version=version,
                parent_document_id=parent_document_id,
                vector_document_id=vector_document_id,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                document_metadata=document_metadata,
            )
        except ValidationError as error:
            raise InvalidDocumentDataError(
                f"Invalid document data: {error}"
            ) from error

        self._ensure_sources_exist(
            user_id=resolved_user_id,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
        )
        self._ensure_parent_document_exists(
            user_id=resolved_user_id,
            parent_document_id=request.parent_document_id,
        )

        if self._find_duplicate_by_checksum(
            user_id=resolved_user_id,
            checksum=request.checksum,
        ):
            raise DuplicateDocumentError(
                "A document with the same checksum already exists."
            )

        document = Document(
            user_id=resolved_user_id,
            title=request.title,
            normalized_title=self._normalize_key(request.title),
            document_type=request.document_type,
            owner_name=request.owner_name,
            normalized_owner_name=(
                self._normalize_key(request.owner_name)
                if request.owner_name
                else None
            ),
            file_name=request.file_name,
            file_extension=request.file_extension,
            file_path=request.file_path,
            mime_type=request.mime_type,
            file_size=request.file_size,
            checksum=request.checksum,
            storage_provider=request.storage_provider,
            status="active",
            processing_status=request.processing_status,
            extraction_error=request.extraction_error,
            sensitivity=request.sensitivity,
            summary=request.summary,
            extracted_text=request.extracted_text,
            keywords=list(request.keywords),
            issued_at=self._to_utc_naive(request.issued_at),
            expires_at=self._to_utc_naive(request.expires_at),
            document_date=self._to_utc_naive(request.document_date),
            version=request.version,
            parent_document_id=request.parent_document_id,
            vector_document_id=request.vector_document_id,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            document_metadata=dict(request.document_metadata or {}),
        )

        try:
            self.db.add(document)
            self.db.commit()
            self.db.refresh(document)

            logger.info(
                "Document created",
                extra={
                    "document_id": document.id,
                    "user_id": resolved_user_id,
                    "document_type": document.document_type,
                    "owner_name": document.owner_name,
                },
            )

            return document

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_error(error):
                raise DuplicateDocumentError(
                    "A document with the same checksum already exists."
                ) from error

            raise InvalidDocumentDataError(
                "Document could not be saved because a database constraint "
                "was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def get_document(
        self,
        *,
        document_id: int,
        user_id: int | None = None,
    ) -> Document | None:
        resolved_user_id = user_id or self.settings.default_user_id

        return (
            self.db.query(Document)
            .filter(
                Document.id == document_id,
                Document.user_id == resolved_user_id,
            )
            .first()
        )

    def list_documents(
        self,
        *,
        query: DocumentSearchQuery | None = None,
        user_id: int | None = None,
    ) -> list[Document]:
        resolved_user_id = user_id or self.settings.default_user_id
        resolved_query = query or DocumentSearchQuery()

        documents_query = self.db.query(Document).filter(
            Document.user_id == resolved_user_id,
        )

        documents_query = self._apply_filters(
            documents_query=documents_query,
            query=resolved_query,
        )

        documents_query = self._apply_search_ranking(
            documents_query=documents_query,
            query=resolved_query,
        )

        return documents_query.limit(resolved_query.limit).all()

    def find_best_match(
        self,
        *,
        query: str,
        owner_name: str | None = None,
        document_type: str | None = None,
        user_id: int | None = None,
    ) -> Document | None:
        search_query = DocumentSearchQuery(
            query=query,
            owner_name=owner_name,
            document_type=document_type,
            status="active",
            limit=1,
        )

        matches = self.list_documents(
            query=search_query,
            user_id=user_id,
        )

        return matches[0] if matches else None

    def list_versions(
        self,
        *,
        document_id: int,
        user_id: int | None = None,
    ) -> list[Document]:
        document = self._get_required_document(
            document_id=document_id,
            user_id=user_id,
        )

        root_document_id = document.parent_document_id or document.id

        return (
            self.db.query(Document)
            .filter(
                Document.user_id == document.user_id,
                or_(
                    Document.id == root_document_id,
                    Document.parent_document_id == root_document_id,
                ),
            )
            .order_by(
                Document.version.desc(),
                Document.created_at.desc(),
                Document.id.desc(),
            )
            .all()
        )

    def list_expiring_documents(
        self,
        *,
        within_days: int = 30,
        user_id: int | None = None,
    ) -> list[Document]:
        if within_days < 0:
            raise InvalidDocumentDataError(
                "within_days cannot be negative."
            )

        resolved_user_id = user_id or self.settings.default_user_id
        now = datetime.now(UTC).replace(tzinfo=None)
        expires_before = now + timedelta(days=within_days)

        return (
            self.db.query(Document)
            .filter(
                Document.user_id == resolved_user_id,
                Document.status == "active",
                Document.expires_at.is_not(None),
                Document.expires_at >= now,
                Document.expires_at <= expires_before,
            )
            .order_by(
                Document.expires_at.asc(),
                Document.id.asc(),
            )
            .all()
        )

    def mark_processing(
        self,
        *,
        document_id: int,
        user_id: int | None = None,
    ) -> Document:
        document = self._get_required_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document.status == "archived":
            raise InvalidDocumentStateTransitionError(
                "Archived documents cannot be processed."
            )

        document.processing_status = "processing"
        document.extraction_error = None

        return self._commit_document(document)

    def mark_processed(
        self,
        *,
        document_id: int,
        summary: str | None = None,
        extracted_text: str | None = None,
        keywords: list[str] | None = None,
        vector_document_id: str | None = None,
        user_id: int | None = None,
    ) -> Document:
        document = self._get_required_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document.status == "archived":
            raise InvalidDocumentStateTransitionError(
                "Archived documents cannot be processed."
            )

        document.processing_status = "completed"
        document.extraction_error = None

        if summary is not None:
            document.summary = " ".join(summary.split()) or None

        if extracted_text is not None:
            document.extracted_text = extracted_text

        if keywords is not None:
            document.keywords = self._normalize_keywords(keywords)

        if vector_document_id is not None:
            document.vector_document_id = (
                " ".join(vector_document_id.split()) or None
            )

        return self._commit_document(document)

    def mark_processing_failed(
        self,
        *,
        document_id: int,
        extraction_error: str,
        user_id: int | None = None,
    ) -> Document:
        document = self._get_required_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document.status == "archived":
            raise InvalidDocumentStateTransitionError(
                "Archived documents cannot be processed."
            )

        normalized_error = " ".join(extraction_error.split())

        if not normalized_error:
            raise InvalidDocumentDataError(
                "Document extraction error cannot be empty."
            )

        document.processing_status = "failed"
        document.extraction_error = normalized_error

        return self._commit_document(document)

    def archive_document(
        self,
        *,
        document_id: int,
        user_id: int | None = None,
    ) -> Document:
        document = self._get_required_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document.status == "archived":
            return document

        document.status = "archived"
        document.archived_at = datetime.now(UTC).replace(tzinfo=None)

        return self._commit_document(document)

    def restore_document(
        self,
        *,
        document_id: int,
        user_id: int | None = None,
    ) -> Document:
        document = self._get_required_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document.status == "active":
            return document

        document.status = "active"
        document.archived_at = None

        return self._commit_document(document)

    def update_document(
        self,
        *,
        document_id: int,
        request: DocumentUpdateRequest,
        user_id: int | None = None,
    ) -> Document:
        if request.action == "archive":
            return self.archive_document(
                document_id=document_id,
                user_id=user_id,
            )

        if request.action == "restore":
            return self.restore_document(
                document_id=document_id,
                user_id=user_id,
            )

        raise InvalidDocumentStateTransitionError(
            f"Unsupported document action: {request.action}"
        )

    def _apply_filters(
        self,
        *,
        documents_query,
        query: DocumentSearchQuery,
    ):
        if query.status is not None:
            documents_query = documents_query.filter(
                Document.status == query.status,
            )

        if query.document_type is not None:
            documents_query = documents_query.filter(
                Document.document_type == query.document_type,
            )

        if query.sensitivity is not None:
            documents_query = documents_query.filter(
                Document.sensitivity == query.sensitivity,
            )

        if query.processing_status is not None:
            documents_query = documents_query.filter(
                Document.processing_status == query.processing_status,
            )

        if query.owner_name is not None:
            documents_query = documents_query.filter(
                Document.normalized_owner_name
                == self._normalize_key(query.owner_name),
            )

        if query.created_after is not None:
            documents_query = documents_query.filter(
                Document.created_at >= self._to_utc_naive(
                    query.created_after
                ),
            )

        if query.created_before is not None:
            documents_query = documents_query.filter(
                Document.created_at <= self._to_utc_naive(
                    query.created_before
                ),
            )

        if query.expires_after is not None:
            documents_query = documents_query.filter(
                Document.expires_at >= self._to_utc_naive(
                    query.expires_after
                ),
            )

        if query.expires_before is not None:
            documents_query = documents_query.filter(
                Document.expires_at <= self._to_utc_naive(
                    query.expires_before
                ),
            )

        return documents_query

    def _apply_search_ranking(
        self,
        *,
        documents_query,
        query: DocumentSearchQuery,
    ):
        if query.query is None:
            return documents_query.order_by(
                Document.created_at.desc(),
                Document.id.desc(),
            )

        normalized_query = self._normalize_key(query.query)
        search_text = f"%{normalized_query}%"
        raw_search_text = f"%{query.query.strip().lower()}%"
        query_tokens = self._query_tokens(query.query)

        ranking = (
            case(
                (Document.normalized_title == normalized_query, 100),
                else_=0,
            )
            + case(
                (Document.normalized_owner_name == normalized_query, 50),
                else_=0,
            )
            + case(
                (Document.normalized_title.like(search_text), 40),
                else_=0,
            )
            + case(
                (Document.file_name.ilike(raw_search_text), 30),
                else_=0,
            )
            + case(
                (Document.summary.ilike(raw_search_text), 20),
                else_=0,
            )
            + case(
                (Document.extracted_text.ilike(raw_search_text), 10),
                else_=0,
            )
        )
        token_conditions = []

        for token in query_tokens:
            token_text = f"%{token}%"
            raw_token_text = f"%{token}%"

            token_conditions.extend(
                [
                    Document.normalized_title.like(token_text),
                    Document.normalized_owner_name.like(token_text),
                    Document.file_name.ilike(raw_token_text),
                    Document.summary.ilike(raw_token_text),
                    Document.extracted_text.ilike(raw_token_text),
                ]
            )

            ranking = (
                ranking
                + case(
                    (Document.normalized_title.like(token_text), 12),
                    else_=0,
                )
                + case(
                    (Document.normalized_owner_name.like(token_text), 10),
                    else_=0,
                )
                + case(
                    (Document.file_name.ilike(raw_token_text), 8),
                    else_=0,
                )
                + case(
                    (Document.summary.ilike(raw_token_text), 6),
                    else_=0,
                )
                + case(
                    (Document.extracted_text.ilike(raw_token_text), 4),
                    else_=0,
                )
            )

        return (
            documents_query.filter(
                or_(
                    Document.normalized_title.like(search_text),
                    Document.normalized_owner_name.like(search_text),
                    Document.file_name.ilike(raw_search_text),
                    Document.summary.ilike(raw_search_text),
                    Document.extracted_text.ilike(raw_search_text),
                    *token_conditions,
                )
            )
            .order_by(
                ranking.desc(),
                Document.created_at.desc(),
                Document.id.desc(),
            )
        )

    def _get_required_document(
        self,
        *,
        document_id: int,
        user_id: int | None = None,
    ) -> Document:
        document = self.get_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document is None:
            raise DocumentNotFoundError("Document not found.")

        return document

    def _commit_document(self, document: Document) -> Document:
        try:
            self.db.commit()
            self.db.refresh(document)
            return document

        except IntegrityError as error:
            self.db.rollback()
            raise InvalidDocumentDataError(
                "Document could not be updated because a database constraint "
                "was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def _ensure_sources_exist(
        self,
        *,
        user_id: int,
        source_message_id: int | None,
        source_memory_id: int | None,
    ) -> None:
        if source_message_id is not None:
            message_exists = (
                self.db.query(Message.id)
                .filter(
                    Message.id == source_message_id,
                    Message.user_id == user_id,
                )
                .first()
                is not None
            )

            if not message_exists:
                raise DocumentSourceNotFoundError(
                    "Source message not found."
                )

        if source_memory_id is not None:
            memory_exists = (
                self.db.query(Memory.id)
                .filter(
                    Memory.id == source_memory_id,
                    Memory.user_id == user_id,
                    Memory.is_active.is_(True),
                )
                .first()
                is not None
            )

            if not memory_exists:
                raise DocumentSourceNotFoundError(
                    "Source memory not found."
                )

    def _ensure_parent_document_exists(
        self,
        *,
        user_id: int,
        parent_document_id: int | None,
    ) -> None:
        if parent_document_id is None:
            return

        parent_exists = (
            self.db.query(Document.id)
            .filter(
                Document.id == parent_document_id,
                Document.user_id == user_id,
            )
            .first()
            is not None
        )

        if not parent_exists:
            raise DocumentNotFoundError("Parent document not found.")

    def _find_duplicate_by_checksum(
        self,
        *,
        user_id: int,
        checksum: str,
    ) -> Document | None:
        return (
            self.db.query(Document)
            .filter(
                Document.user_id == user_id,
                Document.checksum == checksum,
            )
            .first()
        )

    def _normalize_key(self, value: str | None) -> str:
        if value is None:
            return ""

        normalized = unicodedata.normalize("NFKC", value)
        normalized = " ".join(normalized.casefold().split())
        return normalized

    def _query_tokens(self, value: str) -> list[str]:
        normalized = self._normalize_key(value)
        raw_tokens = re.findall(r"[a-z0-9]+", normalized)
        stopwords = {
            "a",
            "an",
            "and",
            "card",
            "document",
            "file",
            "for",
            "give",
            "me",
            "my",
            "of",
            "please",
            "send",
            "show",
            "the",
            "to",
        }

        tokens: list[str] = []

        for token in raw_tokens:
            if len(token) < 2 or token in stopwords:
                continue

            if token not in tokens:
                tokens.append(token)

        return tokens[:10]

    def _normalize_keywords(self, values: list[str]) -> list[str]:
        normalized_keywords: list[str] = []

        for value in values:
            keyword = self._normalize_key(value)

            if keyword and keyword not in normalized_keywords:
                normalized_keywords.append(keyword)

        return normalized_keywords[:50]

    def _to_utc_naive(
        self,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None:
            return value

        return value.astimezone(UTC).replace(tzinfo=None)

    def _is_duplicate_error(self, error: IntegrityError) -> bool:
        return "uq_documents_user_checksum" in str(error.orig)
