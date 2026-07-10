from backend.app.services.document_ingestion import DocumentIngestionService
from backend.app.services.document_extraction import EmptyDocumentExtractionError


class FakeDb:
    def refresh(self, _document) -> None:
        return None


class FakeDocument:
    id = 1
    checksum = "checksum"
    keywords = ["resume"]


class FakeExtractionResult:
    extracted_text = (
        "Rahul resume with work experience, education, skills, projects, "
        "and certifications."
    )
    metadata = {"page_count": 1}


class FakeExtractionService:
    def extract_file(self, _file_path):
        return FakeExtractionResult()


class EmptyExtractionService:
    def extract_file(self, _file_path):
        raise EmptyDocumentExtractionError(
            "No text could be extracted. If this is a scanned PDF/image, OCR is required."
        )


class FakeKeywordResult:
    keywords = ["rahul", "resume", "skills"]
    phrase_keywords = ["resume"]
    extracted_identifiers = {}


class FakeKeywordService:
    def extract_keywords(self, **kwargs):
        return FakeKeywordResult()


class FakeDocumentService:
    def __init__(self) -> None:
        self.last_create_kwargs = None

    def create_document(self, **kwargs):
        self.last_create_kwargs = kwargs
        document = FakeDocument()
        document.checksum = kwargs["checksum"]
        document.keywords = kwargs["keywords"]
        return document


class FakeIndexingResult:
    chunk_count = 1
    vector_chunk_ids = ["document:1:1:chunk:0"]


class FakeIndexingService:
    def __init__(self) -> None:
        self.vector_store_service = type(
            "VectorStore",
            (),
            {"collection_name": "document_chunks"},
        )()

    def index_document(self, *, document_id, user_id):
        assert document_id == 1
        assert user_id == 1
        return FakeIndexingResult()


def test_document_ingestion_indexes_into_document_chunk_collection() -> None:
    service = DocumentIngestionService(db=object())

    assert (
        service.indexing_service.vector_store_service.collection_name
        == "document_chunks"
    )


def test_document_ingestion_auto_detects_document_type(tmp_path) -> None:
    file_path = tmp_path / "rahul-resume.pdf"
    file_path.write_bytes(b"resume bytes")
    document_service = FakeDocumentService()

    service = DocumentIngestionService(
        db=FakeDb(),
        document_service=document_service,
        extraction_service=FakeExtractionService(),
        keyword_service=FakeKeywordService(),
        indexing_service=FakeIndexingService(),
    )

    result = service.ingest_local_file(
        file_path=file_path,
        title="Rahul Resume",
        document_type="other",
        user_id=1,
    )

    assert result.document.id == 1
    assert document_service.last_create_kwargs["document_type"] == "resume"
    detection_metadata = document_service.last_create_kwargs[
        "document_metadata"
    ]["keywords"]["document_type_detection"]
    assert detection_metadata["document_type"] == "resume"
    assert detection_metadata["confidence"] >= 0.9


def test_document_ingestion_preserves_explicit_document_type(tmp_path) -> None:
    file_path = tmp_path / "rahul-resume.pdf"
    file_path.write_bytes(b"resume bytes")
    document_service = FakeDocumentService()

    service = DocumentIngestionService(
        db=FakeDb(),
        document_service=document_service,
        extraction_service=FakeExtractionService(),
        keyword_service=FakeKeywordService(),
        indexing_service=FakeIndexingService(),
    )

    service.ingest_local_file(
        file_path=file_path,
        title="Rahul Resume",
        document_type="legal",
        user_id=1,
    )

    assert document_service.last_create_kwargs["document_type"] == "legal"
    detection_metadata = document_service.last_create_kwargs[
        "document_metadata"
    ]["keywords"]["document_type_detection"]
    assert detection_metadata["confidence"] == 1.0
    assert detection_metadata["reason"] == "document type was supplied explicitly"


def test_document_ingestion_saves_metadata_only_when_scanned_pdf_has_no_text(
    tmp_path,
) -> None:
    file_path = tmp_path / "rahul-aadhaar.pdf"
    file_path.write_bytes(b"scanned pdf bytes")
    document_service = FakeDocumentService()

    service = DocumentIngestionService(
        db=FakeDb(),
        document_service=document_service,
        extraction_service=EmptyExtractionService(),
        keyword_service=FakeKeywordService(),
        indexing_service=FakeIndexingService(),
    )

    result = service.ingest_local_file(
        file_path=file_path,
        title="Rahul Aadhaar",
        document_type="other",
        user_id=1,
    )

    assert result.document.id == 1
    create_kwargs = document_service.last_create_kwargs
    assert "metadata only document fallback" in create_kwargs["extracted_text"]
    assert create_kwargs["document_metadata"]["extraction"][
        "extraction_fallback"
    ] is True
    assert create_kwargs["document_type"] == "identity"
