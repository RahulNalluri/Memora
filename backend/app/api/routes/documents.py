from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.schemas.document import (
    DocumentCreateRequest,
    DocumentProcessingStatus,
    DocumentRead,
    DocumentSearchQuery,
    DocumentSensitivity,
    DocumentStatus,
    DocumentType,
    DocumentUpdateRequest,
)
from backend.app.services.document import (
    DocumentNotFoundError,
    DocumentService,
    DocumentSourceNotFoundError,
    DuplicateDocumentError,
    InvalidDocumentDataError,
    InvalidDocumentStateTransitionError,
)


router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", response_model=list[DocumentRead])
def list_documents(
    query: str | None = Query(default=None, max_length=500),
    owner_name: str | None = Query(default=None, max_length=255),
    document_type: DocumentType | None = None,
    sensitivity: DocumentSensitivity | None = None,
    processing_status: DocumentProcessingStatus | None = None,
    status_filter: DocumentStatus = Query(
        default=DocumentStatus.ACTIVE,
        alias="status",
    ),
    expires_before: datetime | None = None,
    expires_after: datetime | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> list[DocumentRead]:
    document_service = DocumentService(db=db)

    try:
        search_query = DocumentSearchQuery(
            query=query,
            owner_name=owner_name,
            document_type=document_type,
            sensitivity=sensitivity,
            processing_status=processing_status,
            status=status_filter,
            expires_before=expires_before,
            expires_after=expires_after,
            limit=limit,
        )

        return document_service.list_documents(
            query=search_query,
            user_id=user_id,
        )
    except (InvalidDocumentDataError, ValidationError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.get("/best-match", response_model=DocumentRead)
def find_best_matching_document(
    query: str = Query(min_length=1, max_length=500),
    owner_name: str | None = Query(default=None, max_length=255),
    document_type: DocumentType | None = None,
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> DocumentRead:
    cleaned_query = " ".join(query.split())

    if not cleaned_query:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="query cannot be empty",
        )

    document_service = DocumentService(db=db)
    document = document_service.find_best_match(
        query=cleaned_query,
        owner_name=owner_name,
        document_type=document_type,
        user_id=user_id,
    )

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching document found.",
        )

    return document


@router.get("/expiring", response_model=list[DocumentRead])
def list_expiring_documents(
    within_days: int = Query(default=30, ge=0, le=365),
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> list[DocumentRead]:
    document_service = DocumentService(db=db)

    try:
        return document_service.list_expiring_documents(
            within_days=within_days,
            user_id=user_id,
        )
    except InvalidDocumentDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error


@router.post(
    "",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_document(
    request: DocumentCreateRequest,
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> DocumentRead:
    document_service = DocumentService(db=db)

    try:
        return document_service.create_document(
            title=request.title,
            document_type=request.document_type,
            owner_name=request.owner_name,
            file_name=request.file_name,
            file_extension=request.file_extension,
            file_path=request.file_path,
            mime_type=request.mime_type,
            file_size=request.file_size,
            checksum=request.checksum,
            storage_provider=request.storage_provider,
            sensitivity=request.sensitivity,
            processing_status=request.processing_status,
            extraction_error=request.extraction_error,
            summary=request.summary,
            extracted_text=request.extracted_text,
            keywords=request.keywords,
            issued_at=request.issued_at,
            expires_at=request.expires_at,
            document_date=request.document_date,
            version=request.version,
            parent_document_id=request.parent_document_id,
            vector_document_id=request.vector_document_id,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            document_metadata=request.document_metadata,
            user_id=user_id,
        )
    except InvalidDocumentDataError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except DuplicateDocumentError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except DocumentSourceNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except DocumentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: int,
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> DocumentRead:
    document_service = DocumentService(db=db)
    document = document_service.get_document(
        document_id=document_id,
        user_id=user_id,
    )

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return document


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> FileResponse:
    document_service = DocumentService(db=db)
    document = document_service.get_document(
        document_id=document_id,
        user_id=user_id,
    )

    if document is None or document.status != DocumentStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    if document.storage_provider != "local":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document is not stored in local filesystem storage.",
        )

    document_path = Path(document.file_path).expanduser().resolve()

    if not document_path.exists() or not document_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document file not found.",
        )

    return FileResponse(
        path=document_path,
        media_type=document.mime_type,
        filename=document.file_name,
    )


@router.get("/{document_id}/versions", response_model=list[DocumentRead])
def list_document_versions(
    document_id: int,
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> list[DocumentRead]:
    document_service = DocumentService(db=db)

    try:
        return document_service.list_versions(
            document_id=document_id,
            user_id=user_id,
        )
    except DocumentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error


@router.patch("/{document_id}", response_model=DocumentRead)
def update_document(
    document_id: int,
    request: DocumentUpdateRequest,
    user_id: int = 1,
    db: Session = Depends(get_db),
) -> DocumentRead:
    document_service = DocumentService(db=db)

    try:
        return document_service.update_document(
            document_id=document_id,
            request=request,
            user_id=user_id,
        )
    except DocumentNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except InvalidDocumentStateTransitionError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
