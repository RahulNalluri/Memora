from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from backend.app.db.models import Document, DocumentChunk
from backend.app.services.embedding import EmbeddingService
from backend.app.services.vector_store import VectorStoreService


class DocumentIndexingServiceError(Exception):
    pass


class DocumentIndexingDocumentNotFoundError(DocumentIndexingServiceError):
    pass


class DocumentIndexingInactiveDocumentError(DocumentIndexingServiceError):
    pass


class DocumentIndexingFailedError(DocumentIndexingServiceError):
    pass


@dataclass(frozen=True, slots=True)
class DocumentChunkingConfig:
    target_chars: int = 1200
    overlap_chars: int = 150
    target_tokens: int | None = None
    overlap_tokens: int = 40
    max_chunks: int = 200
    batch_size: int = 64


@dataclass(frozen=True, slots=True)
class DocumentIndexingResult:
    document_id: int
    chunk_count: int
    vector_chunk_ids: list[str]


@dataclass(frozen=True, slots=True)
class DocumentTextChunk:
    text: str
    chunk_index: int
    char_start: int | None = None
    char_end: int | None = None
    page_number: int | None = None
    section_title: str | None = None


class DocumentChunkingService:
    def __init__(
        self,
        config: DocumentChunkingConfig | None = None,
    ) -> None:
        self.config = config or DocumentChunkingConfig()

    def chunk_text(self, text: str) -> list[str]:
        return [chunk.text for chunk in self.chunk_text_with_metadata(text)]

    def chunk_text_with_metadata(self, text: str) -> list[DocumentTextChunk]:
        cleaned_text = self._clean_text(text)

        if not cleaned_text:
            return []

        if self.config.target_tokens is not None:
            return self._chunk_by_tokens(cleaned_text)

        return self._chunk_by_chars(cleaned_text)

    def _chunk_by_chars(self, text: str) -> list[DocumentTextChunk]:
        if len(text) <= self.config.target_chars:
            return [
                DocumentTextChunk(
                    text=text,
                    chunk_index=0,
                    char_start=0,
                    char_end=len(text),
                )
            ]

        chunks: list[DocumentTextChunk] = []
        seen_chunks: set[str] = set()
        start = 0
        text_length = len(text)

        while start < text_length and len(chunks) < self.config.max_chunks:
            target_end = min(start + self.config.target_chars, text_length)
            end = self._nearest_boundary(
                text=text,
                start=start,
                target_end=target_end,
            )
            chunk_text = text[start:end].strip()
            dedupe_key = self._dedupe_key(chunk_text)

            if chunk_text and dedupe_key not in seen_chunks:
                seen_chunks.add(dedupe_key)
                chunks.append(
                    DocumentTextChunk(
                        text=chunk_text,
                        chunk_index=len(chunks),
                        char_start=start,
                        char_end=end,
                    )
                )

            if end >= text_length:
                break

            next_start = max(0, end - self.config.overlap_chars)

            if next_start <= start:
                next_start = end

            start = next_start

        return chunks

    def _chunk_by_tokens(self, text: str) -> list[DocumentTextChunk]:
        words = text.split()

        if not words:
            return []

        target_tokens = max(self.config.target_tokens or 260, 1)
        overlap_tokens = max(min(self.config.overlap_tokens, target_tokens // 2), 0)

        chunks: list[DocumentTextChunk] = []
        seen_chunks: set[str] = set()
        start = 0

        while start < len(words) and len(chunks) < self.config.max_chunks:
            end = min(start + target_tokens, len(words))
            chunk_text = " ".join(words[start:end]).strip()
            dedupe_key = self._dedupe_key(chunk_text)

            if chunk_text and dedupe_key not in seen_chunks:
                seen_chunks.add(dedupe_key)
                chunks.append(
                    DocumentTextChunk(
                        text=chunk_text,
                        chunk_index=len(chunks),
                    )
                )

            if end >= len(words):
                break

            next_start = max(0, end - overlap_tokens)

            if next_start <= start:
                next_start = end

            start = next_start

        return chunks

    def _nearest_boundary(
        self,
        *,
        text: str,
        start: int,
        target_end: int,
    ) -> int:
        if target_end >= len(text):
            return len(text)

        minimum_end = start + max(200, self.config.target_chars // 2)

        for marker in ("\n\n", ". ", "\n", " "):
            boundary = text.rfind(marker, minimum_end, target_end)

            if boundary != -1:
                return boundary + len(marker.strip() or marker)

        return target_end

    def _clean_text(self, text: str) -> str:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        paragraphs = []

        for paragraph in normalized.split("\n\n"):
            lines = [" ".join(line.split()) for line in paragraph.split("\n")]
            cleaned_paragraph = "\n".join(line for line in lines if line)

            if cleaned_paragraph:
                paragraphs.append(cleaned_paragraph)

        return "\n\n".join(paragraphs).strip()

    def _dedupe_key(self, value: str) -> str:
        return " ".join(value.casefold().split())


class DocumentIndexingService:
    def __init__(
        self,
        *,
        db: Session,
        embedding_service: EmbeddingService,
        vector_store_service: VectorStoreService,
        chunking_service: DocumentChunkingService | None = None,
        retry_attempts: int = 2,
        retry_delay_seconds: float = 0.2,
    ) -> None:
        self.db = db
        self.embedding_service = embedding_service
        self.vector_store_service = vector_store_service
        self.chunking_service = chunking_service or DocumentChunkingService()
        self.retry_attempts = max(retry_attempts, 0)
        self.retry_delay_seconds = max(retry_delay_seconds, 0)

    def index_document(
        self,
        *,
        document_id: int,
        user_id: int,
    ) -> DocumentIndexingResult:
        document = self._get_document(
            document_id=document_id,
            user_id=user_id,
        )

        if document.status != "active":
            raise DocumentIndexingInactiveDocumentError(
                "Archived documents cannot be indexed."
            )

        source_text = self._source_text(document)
        text_chunks = self.chunking_service.chunk_text_with_metadata(source_text)

        old_vector_chunk_ids = [
            chunk.vector_chunk_id
            for chunk in self._existing_chunks(
                document_id=document.id,
                user_id=document.user_id,
            )
        ]
        new_vector_chunk_ids: list[str] = []

        try:
            document.processing_status = "processing"
            document.extraction_error = None

            for chunk in self._existing_chunks(
                document_id=document.id,
                user_id=document.user_id,
            ):
                self.db.delete(chunk)

            self.db.flush()

            if not text_chunks:
                document.processing_status = "completed"
                document.vector_document_id = None
                self.db.commit()

                self._delete_stale_vectors(
                    old_vector_chunk_ids=old_vector_chunk_ids,
                    new_vector_chunk_ids=[],
                )

                return DocumentIndexingResult(
                    document_id=document.id,
                    chunk_count=0,
                    vector_chunk_ids=[],
                )

            chunk_rows = self._create_chunk_rows(
                document=document,
                text_chunks=text_chunks,
            )
            self.db.flush()

            embeddings = self._with_retries(
                lambda: self.embedding_service.embed_texts(
                    [chunk.chunk_text for chunk in chunk_rows]
                ),
                failure_message="Document embedding failed.",
            )

            vector_payload = [
                {
                    "vector_chunk_id": chunk.vector_chunk_id,
                    "document": chunk.chunk_text,
                    "embedding": embeddings[index],
                    "user_id": chunk.user_id,
                    "document_id": chunk.document_id,
                    "chunk_id": chunk.id,
                    "chunk_index": chunk.chunk_index,
                }
                for index, chunk in enumerate(chunk_rows)
            ]

            self._with_retries(
                lambda: self.vector_store_service.upsert_document_chunks(
                    chunks=vector_payload
                ),
                failure_message="Document vector upsert failed.",
            )

            new_vector_chunk_ids = [
                chunk.vector_chunk_id for chunk in chunk_rows
            ]

            document.vector_document_id = f"document:{document.user_id}:{document.id}"
            document.processing_status = "completed"
            document.extraction_error = None

            try:
                self.db.commit()
            except Exception:
                self.db.rollback()
                self._delete_vectors_safely(new_vector_chunk_ids)
                self._mark_indexing_failed(
                    document_id=document_id,
                    user_id=user_id,
                    error_message="Document database commit failed after vector upsert.",
                )
                raise

            self._delete_stale_vectors(
                old_vector_chunk_ids=old_vector_chunk_ids,
                new_vector_chunk_ids=new_vector_chunk_ids,
            )

            return DocumentIndexingResult(
                document_id=document.id,
                chunk_count=len(chunk_rows),
                vector_chunk_ids=new_vector_chunk_ids,
            )

        except DocumentIndexingServiceError:
            self.db.rollback()
            self._delete_vectors_safely(new_vector_chunk_ids)
            self._mark_indexing_failed(
                document_id=document_id,
                user_id=user_id,
                error_message="Document indexing failed.",
            )
            raise
        except Exception as error:
            self.db.rollback()
            self._delete_vectors_safely(new_vector_chunk_ids)
            self._mark_indexing_failed(
                document_id=document_id,
                user_id=user_id,
                error_message=str(error)[:1000] or "Document indexing failed.",
            )
            raise DocumentIndexingFailedError("Document indexing failed.") from error

    def delete_document_index(
        self,
        *,
        document_id: int,
        user_id: int,
    ) -> None:
        existing_chunks = self._existing_chunks(
            document_id=document_id,
            user_id=user_id,
        )
        vector_chunk_ids = [chunk.vector_chunk_id for chunk in existing_chunks]

        for chunk in existing_chunks:
            self.db.delete(chunk)

        document = self._get_document(
            document_id=document_id,
            user_id=user_id,
        )
        document.vector_document_id = None

        self.db.commit()

        self.vector_store_service.delete_document_chunks(
            vector_chunk_ids=vector_chunk_ids
        )

    def _get_document(
        self,
        *,
        document_id: int,
        user_id: int,
    ) -> Document:
        document = (
            self.db.query(Document)
            .filter(
                Document.id == document_id,
                Document.user_id == user_id,
            )
            .first()
        )

        if document is None:
            raise DocumentIndexingDocumentNotFoundError(
                "Document not found."
            )

        return document

    def _existing_chunks(
        self,
        *,
        document_id: int,
        user_id: int,
    ) -> list[DocumentChunk]:
        return (
            self.db.query(DocumentChunk)
            .filter(
                DocumentChunk.document_id == document_id,
                DocumentChunk.user_id == user_id,
            )
            .order_by(DocumentChunk.chunk_index.asc())
            .all()
        )

    def _create_chunk_rows(
        self,
        *,
        document: Document,
        text_chunks: list[DocumentTextChunk],
    ) -> list[DocumentChunk]:
        chunk_rows: list[DocumentChunk] = []

        for chunk in text_chunks:
            vector_chunk_id = (
                f"document:{document.user_id}:{document.id}:chunk:{chunk.chunk_index}"
            )
            row = DocumentChunk(
                user_id=document.user_id,
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.text,
                chunk_size=len(chunk.text),
                vector_chunk_id=vector_chunk_id,
                chunk_metadata={
                    "source": "document_text",
                    "title": document.title,
                    "document_type": document.document_type,
                    "owner_name": document.owner_name,
                    "page_number": chunk.page_number,
                    "section_title": chunk.section_title,
                    "char_start": chunk.char_start,
                    "char_end": chunk.char_end,
                },
            )
            self.db.add(row)
            chunk_rows.append(row)

        return chunk_rows

    def _with_retries(self, operation, failure_message: str):
        last_error: Exception | None = None

        for attempt in range(self.retry_attempts + 1):
            try:
                return operation()
            except Exception as error:
                last_error = error

                if attempt >= self.retry_attempts:
                    break

                time.sleep(self.retry_delay_seconds * (attempt + 1))

        raise DocumentIndexingFailedError(failure_message) from last_error

    def _delete_stale_vectors(
        self,
        *,
        old_vector_chunk_ids: list[str],
        new_vector_chunk_ids: list[str],
    ) -> None:
        stale_vector_ids = sorted(
            set(old_vector_chunk_ids) - set(new_vector_chunk_ids)
        )
        self._delete_vectors_safely(stale_vector_ids)

    def _delete_vectors_safely(self, vector_chunk_ids: list[str]) -> None:
        if not vector_chunk_ids:
            return

        try:
            self.vector_store_service.delete_document_chunks(
                vector_chunk_ids=vector_chunk_ids
            )
        except Exception:
            return

    def _mark_indexing_failed(
        self,
        *,
        document_id: int,
        user_id: int,
        error_message: str,
    ) -> None:
        try:
            document = (
                self.db.query(Document)
                .filter(
                    Document.id == document_id,
                    Document.user_id == user_id,
                )
                .first()
            )

            if document is None:
                return

            document.processing_status = "failed"
            document.extraction_error = (
                " ".join(error_message.split())[:1000]
                or "Document indexing failed."
            )
            self.db.commit()
        except Exception:
            self.db.rollback()

    def _source_text(self, document: Document) -> str:
        parts = [
            document.title,
            document.owner_name or "",
            document.document_type.replace("_", " "),
            document.summary or "",
            document.extracted_text or "",
            " ".join(document.keywords or []),
        ]

        return "\n\n".join(part for part in parts if part).strip()
