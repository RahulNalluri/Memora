from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.services.document import (
    DocumentNotFoundError,
    DuplicateDocumentError,
)
from backend.app.services.document_extraction import EmptyDocumentExtractionError
from backend.app.services.document_ingestion import (
    UnsupportedDocumentIngestionFileError,
)


NOW = datetime(2026, 7, 5, 9, 0, 0)


class FakeDocument:
    def __init__(
        self,
        document_id: int = 1,
        title: str = "Rahul Aadhaar Card",
        document_type: str = "identity",
        owner_name: str = "Rahul",
        status: str = "active",
        file_path: str = "storage/documents/rahul-aadhaar.pdf",
        storage_provider: str = "local",
    ) -> None:
        self.id = document_id
        self.user_id = 1
        self.title = title
        self.document_type = document_type
        self.owner_name = owner_name
        self.file_name = "rahul-aadhaar.pdf"
        self.file_extension = "pdf"
        self.file_path = file_path
        self.mime_type = "application/pdf"
        self.file_size = 87100
        self.checksum = f"checksum-{document_id}"
        self.storage_provider = storage_provider
        self.sensitivity = "restricted"
        self.processing_status = "completed"
        self.extraction_error = None
        self.summary = "Aadhaar card for Rahul."
        self.extracted_text = "Rahul Aadhaar identity document"
        self.keywords = ["aadhaar", "identity"]
        self.issued_at = None
        self.expires_at = None
        self.document_date = None
        self.version = 1
        self.parent_document_id = None
        self.vector_document_id = None
        self.source_message_id = None
        self.source_memory_id = None
        self.document_metadata = {"source": "test"}
        self.status = status
        self.created_at = NOW
        self.updated_at = NOW
        self.archived_at = NOW if status == "archived" else None


class FakeDocumentService:
    def __init__(self, db) -> None:
        pass

    def list_documents(self, *, query=None, user_id=1):
        assert user_id == 1
        assert query.query == "aadhaar"
        assert query.document_type == "identity"
        assert query.sensitivity == "restricted"
        assert query.processing_status == "completed"
        assert query.status == "active"
        assert query.limit == 10
        return [FakeDocument()]

    def find_best_match(
        self,
        *,
        query,
        owner_name=None,
        document_type=None,
        user_id=1,
    ):
        assert query == "send me rahul aadhaar"
        assert owner_name == "Rahul"
        assert document_type == "identity"
        assert user_id == 1
        return FakeDocument()

    def list_expiring_documents(self, *, within_days=30, user_id=1):
        assert within_days == 45
        assert user_id == 1
        return [FakeDocument(title="Passport", document_type="identity")]

    def create_document(self, **kwargs):
        assert kwargs["title"] == "Rahul Aadhaar Card"
        assert kwargs["document_type"] == "identity"
        assert kwargs["file_extension"] == "pdf"
        assert kwargs["sensitivity"] == "restricted"
        assert kwargs["processing_status"] == "completed"
        assert kwargs["user_id"] == 1
        return FakeDocument()

    def get_document(self, *, document_id, user_id=1):
        assert user_id == 1
        if document_id == 404:
            return None
        return FakeDocument(document_id=document_id)

    def list_versions(self, *, document_id, user_id=1):
        assert document_id == 1
        assert user_id == 1
        return [
            FakeDocument(document_id=1),
            FakeDocument(document_id=2, title="Rahul Aadhaar Card v2"),
        ]

    def update_document(self, *, document_id, request, user_id=1):
        assert document_id == 1
        assert request.action == "archive"
        assert user_id == 1
        return FakeDocument(status="archived")


class MissingBestMatchDocumentService(FakeDocumentService):
    def find_best_match(self, **kwargs):
        return None


class DuplicateCreateDocumentService(FakeDocumentService):
    def create_document(self, **kwargs):
        raise DuplicateDocumentError("Document already exists.")


class MissingDocumentService(FakeDocumentService):
    def get_document(self, *, document_id, user_id=1):
        return None

    def list_versions(self, *, document_id, user_id=1):
        raise DocumentNotFoundError("Document not found.")

    def update_document(self, *, document_id, request, user_id=1):
        raise DocumentNotFoundError("Document not found.")


class ArchivedDocumentService(FakeDocumentService):
    def get_document(self, *, document_id, user_id=1):
        return FakeDocument(document_id=document_id, status="archived")


class RemoteDocumentService(FakeDocumentService):
    def get_document(self, *, document_id, user_id=1):
        return FakeDocument(
            document_id=document_id,
            file_path="s3://memora/documents/rahul-aadhaar.pdf",
            storage_provider="s3",
        )


class FakeDocumentIngestionResult:
    def __init__(self, document: FakeDocument) -> None:
        self.document = document
        self.extracted_character_count = 23
        self.keyword_count = 2
        self.chunk_count = 1
        self.vector_chunk_ids = ["document:1:1:chunk:0"]
        self.reused_existing_document = False
        self.indexed = True


class FakeDocumentIngestionService:
    def __init__(self, db) -> None:
        pass

    def ingest_local_file(
        self,
        *,
        file_path,
        title=None,
        document_type="other",
        owner_name=None,
        sensitivity="medium",
        user_id=None,
        extra_metadata=None,
        index_immediately=None,
    ):
        resolved_path = Path(file_path)
        assert resolved_path.exists()
        assert resolved_path.read_bytes() == b"pdf bytes"
        assert title == "Rahul Aadhaar"
        assert document_type == "identity"
        assert owner_name == "Rahul"
        assert sensitivity == "restricted"
        assert user_id == 1
        assert extra_metadata["source"] == "chat_upload"
        assert extra_metadata["uploaded_file_name"] == "rahul-aadhaar.pdf"
        assert index_immediately is True

        return FakeDocumentIngestionResult(
            FakeDocument(
                title="Rahul Aadhaar",
                file_path=str(resolved_path),
            )
        )


class UnsupportedDocumentIngestionService(FakeDocumentIngestionService):
    def ingest_local_file(self, **kwargs):
        raise UnsupportedDocumentIngestionFileError("Unsupported document file.")


class FailedExtractionDocumentIngestionService(FakeDocumentIngestionService):
    def ingest_local_file(self, **kwargs):
        raise EmptyDocumentExtractionError(
            "No text could be extracted. If this is a scanned PDF/image, OCR is required."
        )


def override_get_db():
    yield None


def document_payload() -> dict:
    return {
        "title": "Rahul Aadhaar Card",
        "document_type": "identity",
        "owner_name": "Rahul",
        "file_name": "rahul-aadhaar.pdf",
        "file_extension": "pdf",
        "file_path": "storage/documents/rahul-aadhaar.pdf",
        "mime_type": "application/pdf",
        "file_size": 87100,
        "checksum": "checksum-1",
        "storage_provider": "local",
        "sensitivity": "restricted",
        "processing_status": "completed",
        "summary": "Aadhaar card for Rahul.",
        "extracted_text": "Rahul Aadhaar identity document",
        "keywords": ["aadhaar", "identity"],
        "document_metadata": {"source": "test"},
    }


def test_list_documents_passes_search_filters(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/documents"
            "?query=aadhaar"
            "&document_type=identity"
            "&sensitivity=restricted"
            "&processing_status=completed"
            "&limit=10"
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload[0]["title"] == "Rahul Aadhaar Card"
        assert payload[0]["sensitivity"] == "restricted"
    finally:
        app.dependency_overrides.clear()


def test_find_best_matching_document_returns_match(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get(
            "/documents/best-match"
            "?query=send%20me%20rahul%20aadhaar"
            "&owner_name=Rahul"
            "&document_type=identity"
        )

        assert response.status_code == 200
        assert response.json()["title"] == "Rahul Aadhaar Card"
    finally:
        app.dependency_overrides.clear()


def test_find_best_matching_document_returns_404_when_missing(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        MissingBestMatchDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/best-match?query=missing")

        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_create_document_returns_created_document(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post("/documents", json=document_payload())

        assert response.status_code == 201
        assert response.json()["title"] == "Rahul Aadhaar Card"
    finally:
        app.dependency_overrides.clear()


def test_create_document_rejects_duplicate_checksum(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        DuplicateCreateDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post("/documents", json=document_payload())

        assert response.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_create_document_rejects_invalid_payload() -> None:
    client = TestClient(app)

    response = client.post(
        "/documents",
        json={
            **document_payload(),
            "mime_type": "application/x-msdownload",
        },
    )

    assert response.status_code == 422


def test_upload_document_ingests_uploaded_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentIngestionService",
        FakeDocumentIngestionService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.documents._document_upload_path",
        lambda upload_file_name, user_id: tmp_path / upload_file_name,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/documents/upload",
            data={
                "title": "Rahul Aadhaar",
                "document_type": "identity",
                "owner_name": "Rahul",
                "sensitivity": "restricted",
                "user_id": "1",
            },
            files={
                "file": (
                    "rahul-aadhaar.pdf",
                    b"pdf bytes",
                    "application/pdf",
                )
            },
        )

        assert response.status_code == 201
        payload = response.json()
        assert payload["title"] == "Rahul Aadhaar"
        assert payload["file_name"] == "rahul-aadhaar.pdf"
    finally:
        app.dependency_overrides.clear()


def test_upload_document_rejects_missing_filename() -> None:
    client = TestClient(app)

    response = client.post(
        "/documents/upload",
        files={"file": ("", b"pdf bytes", "application/pdf")},
    )

    assert response.status_code == 422


def test_upload_document_rejects_unsupported_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentIngestionService",
        UnsupportedDocumentIngestionService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.documents._document_upload_path",
        lambda upload_file_name, user_id: tmp_path / upload_file_name,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/documents/upload",
            files={
                "file": (
                    "malware.exe",
                    b"pdf bytes",
                    "application/octet-stream",
                )
            },
        )

        assert response.status_code == 415
    finally:
        app.dependency_overrides.clear()


def test_upload_document_returns_400_for_extraction_failure(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentIngestionService",
        FailedExtractionDocumentIngestionService,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.documents._document_upload_path",
        lambda upload_file_name, user_id: tmp_path / upload_file_name,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.post(
            "/documents/upload",
            files={
                "file": (
                    "scanned.pdf",
                    b"pdf bytes",
                    "application/pdf",
                )
            },
        )

        assert response.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_get_document_returns_document(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/1")

        assert response.status_code == 200
        assert response.json()["id"] == 1
    finally:
        app.dependency_overrides.clear()


def test_get_document_returns_404_for_missing_document(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        MissingDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/404")

        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_download_document_returns_file(monkeypatch, tmp_path) -> None:
    document_path = tmp_path / "rahul-aadhaar.pdf"
    document_path.write_bytes(b"%PDF-1.4 test pdf")

    class DownloadDocumentService(FakeDocumentService):
        def get_document(self, *, document_id, user_id=1):
            assert document_id == 1
            assert user_id == 1
            return FakeDocument(
                document_id=document_id,
                file_path=str(document_path),
            )

    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        DownloadDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/1/download")

        assert response.status_code == 200
        assert response.content == b"%PDF-1.4 test pdf"
        assert response.headers["content-type"] == "application/pdf"
        assert "rahul-aadhaar.pdf" in response.headers["content-disposition"]
    finally:
        app.dependency_overrides.clear()


def test_download_document_returns_404_for_missing_document(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        MissingDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/404/download")

        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_download_document_returns_404_for_missing_file(monkeypatch, tmp_path) -> None:
    missing_path = tmp_path / "missing.pdf"

    class MissingFileDocumentService(FakeDocumentService):
        def get_document(self, *, document_id, user_id=1):
            return FakeDocument(
                document_id=document_id,
                file_path=str(missing_path),
            )

    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        MissingFileDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/1/download")

        assert response.status_code == 404
        assert response.json()["detail"] == "Document file not found."
    finally:
        app.dependency_overrides.clear()


def test_download_document_returns_404_for_archived_document(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        ArchivedDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/1/download")

        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_download_document_rejects_remote_storage(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        RemoteDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/1/download")

        assert response.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_list_document_versions(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/1/versions")

        assert response.status_code == 200
        assert len(response.json()) == 2
    finally:
        app.dependency_overrides.clear()


def test_list_expiring_documents(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/documents/expiring?within_days=45")

        assert response.status_code == 200
        assert response.json()[0]["title"] == "Passport"
    finally:
        app.dependency_overrides.clear()


def test_update_document_archives_document(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.documents.DocumentService",
        FakeDocumentService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.patch(
            "/documents/1",
            json={"action": "archive"},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "archived"
    finally:
        app.dependency_overrides.clear()
