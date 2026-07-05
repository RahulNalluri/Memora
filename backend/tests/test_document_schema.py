from datetime import datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.document import (
    DocumentCreateRequest,
    DocumentRead,
    DocumentSearchQuery,
    DocumentUpdateRequest,
)


def test_document_create_request_normalizes_data() -> None:
    request = DocumentCreateRequest(
        title="  Rahul Aadhar Card  ",
        document_type="identity",
        owner_name="  Rahul  ",
        file_name="  rahul-aadhar.pdf  ",
        file_path="  storage/documents/rahul-aadhar.pdf  ",
        mime_type=" application/pdf ",
        file_size=1024,
        checksum=" ABC123 ",
        keywords=["Aadhar", " identity ", "aadhar"],
    )

    assert request.title == "Rahul Aadhar Card"
    assert request.document_type == "identity"
    assert request.owner_name == "Rahul"
    assert request.checksum == "abc123"
    assert request.keywords == ["aadhar", "identity"]


def test_document_create_request_rejects_empty_title() -> None:
    with pytest.raises(ValidationError):
        DocumentCreateRequest(
            title="   ",
            document_type="identity",
            file_name="aadhar.pdf",
            file_path="storage/documents/aadhar.pdf",
            mime_type="application/pdf",
            file_size=100,
        )


def test_document_create_request_rejects_invalid_type() -> None:
    with pytest.raises(ValidationError):
        DocumentCreateRequest(
            title="Document",
            document_type="invalid",
            file_name="document.pdf",
            file_path="storage/documents/document.pdf",
            mime_type="application/pdf",
            file_size=100,
        )


def test_document_create_request_rejects_negative_file_size() -> None:
    with pytest.raises(ValidationError):
        DocumentCreateRequest(
            title="Document",
            document_type="other",
            file_name="document.pdf",
            file_path="storage/documents/document.pdf",
            mime_type="application/pdf",
            file_size=-1,
        )


def test_document_search_query_normalizes_filters() -> None:
    query = DocumentSearchQuery(
        query="  send me my aadhar  ",
        owner_name="  Rahul  ",
        document_type="IDENTITY",
        status="ACTIVE",
        limit=10,
    )

    assert query.query == "send me my aadhar"
    assert query.owner_name == "Rahul"
    assert query.document_type == "identity"
    assert query.status == "active"
    assert query.limit == 10


def test_document_search_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        DocumentSearchQuery(limit=0)


def test_document_update_request_normalizes_action() -> None:
    request = DocumentUpdateRequest(action=" ARCHIVE ")

    assert request.action == "archive"


def test_document_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        DocumentUpdateRequest(action="delete")


def test_document_read_accepts_document_data() -> None:
    document = DocumentRead(
        id=1,
        user_id=1,
        title="Rahul Aadhar Card",
        document_type="identity",
        owner_name="Rahul",
        file_name="rahul-aadhar.pdf",
        file_path="storage/documents/rahul-aadhar.pdf",
        mime_type="application/pdf",
        file_size=1024,
        checksum="abc123",
        summary="Identity document.",
        extracted_text=None,
        keywords=["aadhar", "identity"],
        source_message_id=None,
        source_memory_id=None,
        document_metadata={"issuer": "uidai"},
        status="active",
        created_at=datetime(2026, 7, 5, 9, 0, 0),
        updated_at=datetime(2026, 7, 5, 9, 0, 0),
        archived_at=None,
    )

    assert document.id == 1
    assert document.status == "active"
    assert document.keywords == ["aadhar", "identity"]