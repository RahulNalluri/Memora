from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.db.models import Document, DocumentChunk, User
from backend.app.services.document_indexing import (
    DocumentChunkingConfig,
    DocumentChunkingService,
    DocumentIndexingFailedError,
    DocumentIndexingService,
)


class FakeEmbeddingService:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.last_texts = None
        self.calls = 0

    def embed_texts(self, texts):
        self.calls += 1
        self.last_texts = list(texts)

        if self.fail:
            raise RuntimeError("Embedding failed")

        return [[float(index), 0.1] for index, _text in enumerate(texts)]


class FakeVectorStoreService:
    def __init__(self, fail_upsert: bool = False) -> None:
        self.fail_upsert = fail_upsert
        self.last_upsert_chunks = None
        self.deleted_vector_chunk_ids = []
        self.upsert_calls = 0

    def upsert_document_chunks(self, *, chunks):
        self.upsert_calls += 1

        if self.fail_upsert:
            raise RuntimeError("Vector upsert failed")

        self.last_upsert_chunks = chunks

    def delete_document_chunks(self, *, vector_chunk_ids):
        self.deleted_vector_chunk_ids.append(list(vector_chunk_ids))


def create_session() -> Session:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    return session_factory()


def create_user(db: Session) -> None:
    db.add(
        User(
            id=1,
            email="admin@memora.local",
            display_name="Admin",
            role="admin",
            is_active=True,
        )
    )
    db.commit()


def create_document(db: Session, extracted_text: str) -> Document:
    document = Document(
        user_id=1,
        title="Rahul Aadhaar Card",
        normalized_title="rahul aadhaar card",
        document_type="identity",
        owner_name="Rahul",
        normalized_owner_name="rahul",
        file_name="rahul-aadhaar.pdf",
        file_path="storage/documents/rahul-aadhaar.pdf",
        mime_type="application/pdf",
        file_size=100,
        checksum="document-index-checksum",
        summary="Identity document for Rahul.",
        extracted_text=extracted_text,
        keywords=["aadhaar", "identity"],
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def test_chunking_service_splits_long_text_with_overlap() -> None:
    service = DocumentChunkingService(
        config=DocumentChunkingConfig(
            target_chars=80,
            overlap_chars=10,
            max_chunks=10,
        )
    )
    text = " ".join(f"word{index}" for index in range(60))

    chunks = service.chunk_text(text)

    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)


def test_chunking_service_preserves_paragraph_breaks() -> None:
    service = DocumentChunkingService()
    text = "Section one line.\n\nSection two line."

    chunks = service.chunk_text(text)

    assert chunks == ["Section one line.\n\nSection two line."]


def test_chunking_service_deduplicates_identical_chunks() -> None:
    service = DocumentChunkingService(
        config=DocumentChunkingConfig(
            target_chars=30,
            overlap_chars=0,
            max_chunks=20,
        )
    )
    text = "repeat repeat repeat. " * 20

    chunks = service.chunk_text(text)

    assert len(chunks) == len(set(chunks))


def test_token_chunking_uses_word_windows() -> None:
    service = DocumentChunkingService(
        config=DocumentChunkingConfig(
            target_chars=10_000,
            overlap_chars=0,
            target_tokens=10,
            overlap_tokens=2,
            max_chunks=10,
        )
    )
    text = " ".join(f"word{index}" for index in range(35))

    chunks = service.chunk_text(text)

    assert len(chunks) > 1
    assert all(len(chunk.split()) <= 10 for chunk in chunks)


def test_index_document_creates_chunks_and_vectors() -> None:
    db = create_session()
    create_user(db)
    document = create_document(
        db,
        extracted_text="Rahul Aadhaar number proof and identity record. " * 20,
    )
    embedding_service = FakeEmbeddingService()
    vector_store_service = FakeVectorStoreService()
    service = DocumentIndexingService(
        db=db,
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
        chunking_service=DocumentChunkingService(
            config=DocumentChunkingConfig(target_chars=120, overlap_chars=20)
        ),
    )

    result = service.index_document(
        document_id=document.id,
        user_id=1,
    )

    chunks = db.query(DocumentChunk).filter_by(document_id=document.id).all()
    db.refresh(document)

    assert result.chunk_count == len(chunks)
    assert result.chunk_count > 1
    assert document.processing_status == "completed"
    assert document.extraction_error is None
    assert document.vector_document_id == f"document:1:{document.id}"
    assert embedding_service.last_texts == [chunk.chunk_text for chunk in chunks]
    assert vector_store_service.last_upsert_chunks is not None
    assert vector_store_service.last_upsert_chunks[0]["document_id"] == document.id
    assert vector_store_service.last_upsert_chunks[0]["user_id"] == 1


def test_index_document_replaces_existing_chunks() -> None:
    db = create_session()
    create_user(db)
    document = create_document(
        db,
        extracted_text="First indexing content. " * 20,
    )
    vector_store_service = FakeVectorStoreService()
    service = DocumentIndexingService(
        db=db,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=vector_store_service,
        chunking_service=DocumentChunkingService(
            config=DocumentChunkingConfig(target_chars=100, overlap_chars=10)
        ),
    )

    first_result = service.index_document(
        document_id=document.id,
        user_id=1,
    )

    document.extracted_text = "Second indexing content. " * 5
    document.summary = None
    document.keywords = []
    db.commit()

    second_result = service.index_document(
        document_id=document.id,
        user_id=1,
    )

    chunks = db.query(DocumentChunk).filter_by(document_id=document.id).all()
    expected_stale_vector_ids = sorted(
        set(first_result.vector_chunk_ids) - set(second_result.vector_chunk_ids)
    )

    assert len(chunks) == second_result.chunk_count
    assert any("Second indexing content" in chunk.chunk_text for chunk in chunks)
    assert all("First indexing content" not in chunk.chunk_text for chunk in chunks)
    assert vector_store_service.deleted_vector_chunk_ids[-1] == expected_stale_vector_ids

def test_index_document_marks_failed_when_embedding_fails() -> None:
    db = create_session()
    create_user(db)
    document = create_document(
        db,
        extracted_text="Text that should fail during embedding.",
    )
    service = DocumentIndexingService(
        db=db,
        embedding_service=FakeEmbeddingService(fail=True),
        vector_store_service=FakeVectorStoreService(),
        retry_attempts=0,
    )

    try:
        service.index_document(
            document_id=document.id,
            user_id=1,
        )
    except DocumentIndexingFailedError:
        pass
    else:
        raise AssertionError("Indexing failure should raise.")

    db.refresh(document)
    chunks = db.query(DocumentChunk).filter_by(document_id=document.id).all()

    assert document.processing_status == "failed"
    assert document.extraction_error is not None
    assert chunks == []


def test_index_document_retries_vector_upsert() -> None:
    db = create_session()
    create_user(db)
    document = create_document(
        db,
        extracted_text="Retryable vector upsert content.",
    )
    vector_store_service = FakeVectorStoreService(fail_upsert=True)
    service = DocumentIndexingService(
        db=db,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=vector_store_service,
        retry_attempts=1,
        retry_delay_seconds=0,
    )

    try:
        service.index_document(
            document_id=document.id,
            user_id=1,
        )
    except DocumentIndexingFailedError:
        pass
    else:
        raise AssertionError("Vector failure should raise.")

    assert vector_store_service.upsert_calls == 2
    db.refresh(document)
    assert document.processing_status == "failed"
