from __future__ import annotations

import hashlib
import mimetypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Document
from backend.app.services.document import (
    DocumentService,
    DuplicateDocumentError,
    InvalidDocumentDataError,
)
from backend.app.services.document_classification import (
    DocumentTypeDetectionResult,
    DocumentTypeDetectionService,
)
from backend.app.services.document_extraction import (
    DocumentExtractionError,
    DocumentExtractionService,
    DocumentExtractionResult,
    EmptyDocumentExtractionError,
    OCRDependencyMissingError,
    OCRRequiredDocumentError,
)
from backend.app.services.document_indexing import (
    DocumentChunkingConfig,
    DocumentChunkingService,
    DocumentIndexingFailedError,
    DocumentIndexingService,
)
from backend.app.services.document_keywords import DocumentKeywordService
from backend.app.services.embedding import EmbeddingService
from backend.app.services.vector_store import VectorStoreService


class DocumentIngestionError(Exception):
    pass


class UnsupportedDocumentIngestionFileError(DocumentIngestionError):
    pass


class UnsafeDocumentPathError(DocumentIngestionError):
    pass


@dataclass(frozen=True, slots=True)
class DocumentIngestionConfig:
    allowed_extensions: set[str] = field(
        default_factory=lambda: {
            ".pdf",
            ".txt",
            ".docx",
            ".jpg",
            ".jpeg",
            ".png",
            ".webp",
        }
    )
    allowed_mime_types: set[str] = field(
        default_factory=lambda: {
            "application/pdf",
            "text/plain",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "image/jpeg",
            "image/png",
            "image/webp",
        }
    )
    index_immediately: bool = True
    store_absolute_path: bool = True
    allow_metadata_only_fallback: bool = True


@dataclass(frozen=True, slots=True)
class DocumentIngestionResult:
    document: Document
    extracted_character_count: int
    keyword_count: int
    chunk_count: int
    vector_chunk_ids: list[str]
    reused_existing_document: bool = False
    indexed: bool = True


class DocumentIngestionService:
    def __init__(
        self,
        *,
        db: Session,
        document_service: DocumentService | None = None,
        document_type_detection_service: DocumentTypeDetectionService | None = None,
        extraction_service: DocumentExtractionService | None = None,
        keyword_service: DocumentKeywordService | None = None,
        indexing_service: DocumentIndexingService | None = None,
        config: DocumentIngestionConfig | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.config = config or DocumentIngestionConfig()
        self.document_service = document_service or DocumentService(db=db)
        self.document_type_detection_service = (
            document_type_detection_service or DocumentTypeDetectionService()
        )
        self.extraction_service = extraction_service or DocumentExtractionService()
        self.keyword_service = keyword_service or DocumentKeywordService()
        self.indexing_service = indexing_service or DocumentIndexingService(
            db=db,
            embedding_service=EmbeddingService(),
            vector_store_service=VectorStoreService(
                collection_name="document_chunks"
            ),
            chunking_service=DocumentChunkingService(
                config=DocumentChunkingConfig(
                    target_chars=900,
                    overlap_chars=120,
                    max_chunks=200,
                    batch_size=64,
                )
            ),
        )

    def ingest_local_file(
        self,
        *,
        file_path: str | Path,
        title: str | None = None,
        document_type: str = "other",
        owner_name: str | None = None,
        sensitivity: str = "medium",
        user_id: int | None = None,
        extra_metadata: dict[str, Any] | None = None,
        index_immediately: bool | None = None,
    ) -> DocumentIngestionResult:
        resolved_user_id = user_id or self.settings.default_user_id
        resolved_path = self._resolve_local_file_path(file_path)
        mime_type = self._guess_mime_type(resolved_path)

        self._validate_supported_file(
            file_path=resolved_path,
            mime_type=mime_type,
        )

        resolved_title = " ".join((title or resolved_path.stem).split())

        try:
            extraction = self.extraction_service.extract_file(resolved_path)
        except (
            EmptyDocumentExtractionError,
            OCRDependencyMissingError,
            OCRRequiredDocumentError,
        ) as error:
            if not self.config.allow_metadata_only_fallback:
                raise

            extraction = self._metadata_only_extraction_result(
                title=resolved_title,
                file_name=resolved_path.name,
                document_type=document_type,
                owner_name=owner_name,
                reason=str(error),
            )
        except DocumentExtractionError:
            raise
        except Exception as error:
            raise DocumentIngestionError("Document extraction failed.") from error

        checksum = self._sha256_file(resolved_path)

        preliminary_keyword_result = self.keyword_service.extract_keywords(
            title=resolved_title,
            file_name=resolved_path.name,
            document_type=document_type,
            owner_name=owner_name,
            extracted_text=extraction.extracted_text,
        )
        type_detection_result = self._resolve_document_type(
            supplied_document_type=document_type,
            title=resolved_title,
            file_name=resolved_path.name,
            extracted_text=extraction.extracted_text,
            keywords=preliminary_keyword_result.keywords,
        )
        resolved_document_type = type_detection_result.document_type

        keyword_result = self.keyword_service.extract_keywords(
            title=resolved_title,
            file_name=resolved_path.name,
            document_type=resolved_document_type,
            owner_name=owner_name,
            extracted_text=extraction.extracted_text,
        )

        document = self._create_or_reuse_document(
            title=resolved_title,
            document_type=resolved_document_type,
            owner_name=owner_name,
            file_path=resolved_path,
            mime_type=mime_type,
            checksum=checksum,
            sensitivity=sensitivity,
            extracted_text=extraction.extracted_text,
            keywords=keyword_result.keywords,
            extraction_metadata=extraction.metadata or {},
            keyword_metadata={
                "phrase_keywords": keyword_result.phrase_keywords,
                "extracted_identifiers": keyword_result.extracted_identifiers,
                "document_type_detection": {
                    "document_type": type_detection_result.document_type,
                    "confidence": type_detection_result.confidence,
                    "reason": type_detection_result.reason,
                },
            },
            extra_metadata=extra_metadata or {},
            user_id=resolved_user_id,
        )

        reused_existing_document = document.checksum == checksum and document.id is not None
        should_index = (
            self.config.index_immediately
            if index_immediately is None
            else index_immediately
        )

        if not should_index:
            return DocumentIngestionResult(
                document=document,
                extracted_character_count=len(extraction.extracted_text),
                keyword_count=len(document.keywords or []),
                chunk_count=0,
                vector_chunk_ids=[],
                reused_existing_document=reused_existing_document,
                indexed=False,
            )

        try:
            indexing_result = self.indexing_service.index_document(
                document_id=document.id,
                user_id=resolved_user_id,
            )
        except DocumentIndexingFailedError:
            self._mark_document_failed(
                document_id=document.id,
                user_id=resolved_user_id,
                error_message="Document indexing failed after ingestion.",
            )
            raise
        except Exception as error:
            self._mark_document_failed(
                document_id=document.id,
                user_id=resolved_user_id,
                error_message=str(error)[:1000] or "Document indexing failed.",
            )
            raise DocumentIngestionError("Document indexing failed.") from error

        self.db.refresh(document)

        return DocumentIngestionResult(
            document=document,
            extracted_character_count=len(extraction.extracted_text),
            keyword_count=len(document.keywords or []),
            chunk_count=indexing_result.chunk_count,
            vector_chunk_ids=indexing_result.vector_chunk_ids,
            reused_existing_document=reused_existing_document,
            indexed=True,
        )

    def _create_or_reuse_document(
        self,
        *,
        title: str,
        document_type: str,
        owner_name: str | None,
        file_path: Path,
        mime_type: str,
        checksum: str,
        sensitivity: str,
        extracted_text: str,
        keywords: list[str],
        extraction_metadata: dict[str, Any],
        keyword_metadata: dict[str, Any],
        extra_metadata: dict[str, Any],
        user_id: int,
    ) -> Document:
        try:
            return self.document_service.create_document(
                title=title,
                document_type=document_type,
                owner_name=owner_name,
                file_name=file_path.name,
                file_extension=file_path.suffix.lower().lstrip(".") or None,
                file_path=self._stored_file_path(file_path),
                mime_type=mime_type,
                file_size=file_path.stat().st_size,
                checksum=checksum,
                storage_provider="local",
                sensitivity=sensitivity,
                processing_status="pending",
                summary=self._build_summary(
                    title=title,
                    document_type=document_type,
                    owner_name=owner_name,
                ),
                extracted_text=extracted_text,
                keywords=keywords,
                document_metadata={
                    "source": "local_ingestion",
                    "original_path": str(file_path),
                    "extraction": extraction_metadata,
                    "keywords": keyword_metadata,
                    **extra_metadata,
                },
                user_id=user_id,
            )
        except DuplicateDocumentError:
            document = self._get_duplicate_document(
                checksum=checksum,
                user_id=user_id,
            )

            document.title = title
            document.document_type = document_type
            document.owner_name = owner_name
            document.file_name = file_path.name
            document.file_extension = file_path.suffix.lower().lstrip(".") or None
            document.file_path = self._stored_file_path(file_path)
            document.mime_type = mime_type
            document.file_size = file_path.stat().st_size
            document.sensitivity = sensitivity
            document.summary = self._build_summary(
                title=title,
                document_type=document_type,
                owner_name=owner_name,
            )
            document.extracted_text = extracted_text
            document.keywords = keywords
            document.processing_status = "pending"
            document.extraction_error = None
            document.document_metadata = {
                **(document.document_metadata or {}),
                "source": "local_ingestion",
                "original_path": str(file_path),
                "extraction": extraction_metadata,
                "keywords": keyword_metadata,
            }

            self.db.commit()
            self.db.refresh(document)
            return document

    def _get_duplicate_document(
        self,
        *,
        checksum: str,
        user_id: int,
    ) -> Document:
        document = (
            self.db.query(Document)
            .filter(
                Document.user_id == user_id,
                Document.checksum == checksum,
            )
            .first()
        )

        if document is None:
            raise DocumentIngestionError(
                "Duplicate document exists but could not be loaded."
            )

        return document

    def _mark_document_failed(
        self,
        *,
        document_id: int,
        user_id: int,
        error_message: str,
    ) -> None:
        try:
            self.document_service.mark_processing_failed(
                document_id=document_id,
                extraction_error=error_message,
                user_id=user_id,
            )
        except InvalidDocumentDataError:
            raise
        except Exception:
            self.db.rollback()

    def _metadata_only_extraction_result(
        self,
        *,
        title: str,
        file_name: str,
        document_type: str,
        owner_name: str | None,
        reason: str,
    ) -> DocumentExtractionResult:
        owner_text = f" {owner_name}" if owner_name else ""
        extracted_text = " ".join(
            [
                title,
                file_name,
                document_type.replace("_", " "),
                owner_text,
                "metadata only document fallback",
            ]
        )

        return DocumentExtractionResult(
            extracted_text=" ".join(extracted_text.split()),
            page_count=None,
            pages=None,
            metadata={
                "extractor": "metadata_only_fallback",
                "ocr_used": False,
                "supports_page_metadata": False,
                "extraction_fallback": True,
                "fallback_reason": reason[:1000],
                "note": (
                    "No readable text was extracted, so Memora indexed "
                    "document metadata only."
                ),
            },
        )

    def _resolve_document_type(
        self,
        *,
        supplied_document_type: str,
        title: str,
        file_name: str,
        extracted_text: str,
        keywords: list[str],
    ):
        normalized_type = supplied_document_type.strip().lower()

        if normalized_type and normalized_type != "other":
            return DocumentTypeDetectionResult(
                document_type=normalized_type,
                confidence=1.0,
                reason="document type was supplied explicitly",
            )

        return self.document_type_detection_service.detect_document_type(
            title=title,
            file_name=file_name,
            extracted_text=extracted_text,
            keywords=keywords,
        )

    def _resolve_local_file_path(self, file_path: str | Path) -> Path:
        resolved_path = Path(file_path).expanduser().resolve()

        if not resolved_path.exists():
            raise UnsafeDocumentPathError(f"Document file not found: {resolved_path}")

        if not resolved_path.is_file():
            raise UnsafeDocumentPathError(
                f"Document path is not a file: {resolved_path}"
            )

        return resolved_path

    def _validate_supported_file(
        self,
        *,
        file_path: Path,
        mime_type: str,
    ) -> None:
        extension = file_path.suffix.lower()

        if extension not in self.config.allowed_extensions:
            raise UnsupportedDocumentIngestionFileError(
                "Unsupported document extension for local ingestion."
            )

        if mime_type not in self.config.allowed_mime_types:
            raise UnsupportedDocumentIngestionFileError(
                "Unsupported document MIME type for local ingestion."
            )

    def _stored_file_path(self, file_path: Path) -> str:
        if self.config.store_absolute_path:
            return str(file_path)

        try:
            return str(file_path.relative_to(Path.cwd()))
        except ValueError:
            return str(file_path)

    def _sha256_file(self, file_path: Path) -> str:
        digest = hashlib.sha256()

        with file_path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)

        return digest.hexdigest()

    def _guess_mime_type(self, file_path: Path) -> str:
        mime_type, _encoding = mimetypes.guess_type(str(file_path))

        if mime_type:
            return mime_type

        extension = file_path.suffix.lower()

        if extension == ".pdf":
            return "application/pdf"

        if extension == ".txt":
            return "text/plain"

        if extension == ".docx":
            return (
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            )

        return "application/octet-stream"

    def _build_summary(
        self,
        *,
        title: str,
        document_type: str,
        owner_name: str | None,
    ) -> str:
        owner_text = f" for {owner_name}" if owner_name else ""
        return f"{title} is a {document_type.replace('_', ' ')} document{owner_text}."
