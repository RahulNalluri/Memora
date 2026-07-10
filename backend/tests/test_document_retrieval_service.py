from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.db.models import Document, DocumentChunk, User
from backend.app.services.document_retrieval import (
    DocumentRetrievalConfig,
    DocumentRetrievalService,
)


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.last_text = None

    def embed_text(self, text):
        self.last_text = text
        return [0.1, 0.2]


class FakeVectorStoreService:
    def __init__(
        self,
        chunk_id: int | None = None,
        chunk_ids: list[int] | None = None,
    ) -> None:
        self.chunk_id = chunk_id
        self.chunk_ids = chunk_ids
        self.last_query = None

    def query_document_chunks(self, *, query_embedding, user_id, n_results):
        self.last_query = {
            "query_embedding": query_embedding,
            "user_id": user_id,
            "n_results": n_results,
        }
        chunk_ids = self.chunk_ids or [self.chunk_id]
        return {
            "ids": [
                [
                    f"document:1:{index + 1}:chunk:0"
                    for index, _chunk_id in enumerate(chunk_ids)
                ]
            ],
            "metadatas": [
                [{"chunk_id": chunk_id} for chunk_id in chunk_ids]
            ],
            "distances": [[0.2 for _chunk_id in chunk_ids]],
        }


class ReverseReranker:
    def __init__(self) -> None:
        self.last_query = None

    def rerank(self, *, query, results):
        self.last_query = query
        return list(reversed(results))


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


def create_document_with_chunk(
    db: Session,
    *,
    title: str = "Navya Income Certificate",
    document_type: str = "income_certificate",
    sensitivity: str = "high",
    chunk_text: str = "Income certificate issued for Navya.",
    checksum: str = "document-checksum",
) -> tuple[Document, DocumentChunk]:
    document = Document(
        user_id=1,
        title=title,
        normalized_title=title.lower(),
        document_type=document_type,
        owner_name="Navya",
        normalized_owner_name="navya",
        file_name=f"{checksum}.pdf",
        file_path=f"storage/documents/{checksum}.pdf",
        mime_type="application/pdf",
        file_size=100,
        checksum=checksum,
        summary="Income proof document.",
        extracted_text=chunk_text,
        keywords=["income", "certificate"],
        sensitivity=sensitivity,
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    chunk = DocumentChunk(
        user_id=1,
        document_id=document.id,
        chunk_index=0,
        chunk_text=chunk_text,
        chunk_size=len(chunk_text),
        vector_chunk_id=f"document:1:{document.id}:chunk:0",
    )
    db.add(chunk)
    db.commit()
    db.refresh(chunk)
    db.refresh(document)
    return document, chunk


def test_document_retrieval_matches_keyword_chunks() -> None:
    db = create_session()
    create_user(db)
    document, chunk = create_document_with_chunk(db)
    service = DocumentRetrievalService(db=db)

    results = service.search_hybrid(
        query="send me navya income certificate",
        user_id=1,
    )

    assert results
    assert results[0].document.id == document.id
    assert "chunk_keyword" in results[0].sources
    assert chunk.id in results[0].matched_chunk_ids
    assert "Income certificate" in results[0].matched_chunk_previews[0]


def test_document_retrieval_matches_vector_chunks() -> None:
    db = create_session()
    create_user(db)
    document, chunk = create_document_with_chunk(
        db,
        title="Rahul Medical Report",
        document_type="medical",
        sensitivity="restricted",
        chunk_text="Cardiology report with annual health summary.",
        checksum="medical-report",
    )
    embedding_service = FakeEmbeddingService()
    vector_store_service = FakeVectorStoreService(chunk_id=chunk.id)
    service = DocumentRetrievalService(
        db=db,
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    results = service.search_hybrid(
        query="heart health paper",
        user_id=1,
    )

    assert results
    assert results[0].document.id == document.id
    assert "vector" in results[0].sources
    assert results[0].matched_chunk_ids == [chunk.id]
    assert embedding_service.last_text == "heart health paper"


def test_document_retrieval_expands_synonyms_for_resume() -> None:
    db = create_session()
    create_user(db)
    document, _chunk = create_document_with_chunk(
        db,
        title="Rahul Resume",
        document_type="resume",
        sensitivity="medium",
        chunk_text="Rahul software engineering resume.",
        checksum="rahul-resume",
    )
    service = DocumentRetrievalService(db=db)

    results = service.search_hybrid(
        query="send me my CV",
        user_id=1,
    )

    assert results
    assert results[0].document.id == document.id
    assert "metadata" in results[0].sources


def test_document_retrieval_handles_aadhar_typo_for_aadhaar() -> None:
    db = create_session()
    create_user(db)
    document, _chunk = create_document_with_chunk(
        db,
        title="Rahul Aadhaar Card",
        document_type="identity",
        sensitivity="restricted",
        chunk_text="Rahul Aadhaar identity document.",
        checksum="rahul-aadhaar",
    )
    service = DocumentRetrievalService(db=db)

    results = service.search_hybrid(
        query="send my aadhar",
        user_id=1,
    )

    assert results
    assert results[0].document.id == document.id


def test_document_retrieval_filters_by_document_type() -> None:
    db = create_session()
    create_user(db)
    create_document_with_chunk(
        db,
        title="Rahul Resume",
        document_type="resume",
        chunk_text="Rahul software resume.",
        checksum="resume-filter",
    )
    medical_document, _chunk = create_document_with_chunk(
        db,
        title="Rahul Medical Report",
        document_type="medical",
        sensitivity="restricted",
        chunk_text="Rahul medical health report.",
        checksum="medical-filter",
    )
    service = DocumentRetrievalService(db=db)

    results = service.search_hybrid(
        query="rahul report",
        user_id=1,
        document_type="medical",
    )

    assert results
    assert results[0].document.id == medical_document.id
    assert all(result.document.document_type == "medical" for result in results)


def test_document_retrieval_filters_by_sensitivity() -> None:
    db = create_session()
    create_user(db)
    restricted_document, _chunk = create_document_with_chunk(
        db,
        title="Rahul Aadhaar Card",
        document_type="identity",
        sensitivity="restricted",
        chunk_text="Rahul Aadhaar identity document.",
        checksum="restricted-filter",
    )
    create_document_with_chunk(
        db,
        title="General Certificate",
        document_type="certificate",
        sensitivity="medium",
        chunk_text="General certificate document.",
        checksum="medium-filter",
    )
    service = DocumentRetrievalService(db=db)

    results = service.search_hybrid(
        query="certificate document aadhaar",
        user_id=1,
        sensitivity="restricted",
    )

    assert results
    assert results[0].document.id == restricted_document.id
    assert all(result.document.sensitivity == "restricted" for result in results)


def test_document_retrieval_uses_optional_reranker() -> None:
    db = create_session()
    create_user(db)
    first_document, _chunk = create_document_with_chunk(
        db,
        title="First Certificate",
        document_type="certificate",
        chunk_text="Certificate document one.",
        checksum="first-cert",
    )
    second_document, _chunk = create_document_with_chunk(
        db,
        title="Second Certificate",
        document_type="certificate",
        chunk_text="Certificate document two.",
        checksum="second-cert",
    )
    reranker = ReverseReranker()
    service = DocumentRetrievalService(
        db=db,
        reranker=reranker,
    )

    results = service.search_hybrid(
        query="certificate",
        user_id=1,
        limit=2,
    )

    assert reranker.last_query == "certificate"
    assert {first_document.id, second_document.id} == {
        result.document.id for result in results
    }
    assert results[0].document.id != results[1].document.id


def test_document_retrieval_supports_custom_stopwords_and_synonyms() -> None:
    db = create_session()
    create_user(db)
    document, _chunk = create_document_with_chunk(
        db,
        title="Vehicle Insurance",
        document_type="other",
        chunk_text="Car insurance policy document.",
        checksum="vehicle-insurance",
    )
    service = DocumentRetrievalService(
        db=db,
        config=DocumentRetrievalConfig(
            stopwords={"send", "me"},
            synonyms={"vehicle": {"car"}},
        ),
    )

    results = service.search_hybrid(
        query="send me vehicle policy",
        user_id=1,
    )

    assert results
    assert results[0].document.id == document.id


def test_document_retrieval_suppresses_wrong_type_vector_matches() -> None:
    db = create_session()
    create_user(db)
    resume_document, resume_chunk = create_document_with_chunk(
        db,
        title="Rahul Resume Latest AI",
        document_type="resume",
        sensitivity="medium",
        chunk_text="Rahul software engineering resume with Python and AI projects.",
        checksum="resume-vector-match",
    )
    _aadhaar_document, aadhaar_chunk = create_document_with_chunk(
        db,
        title="Rahul Aadhaar",
        document_type="identity",
        sensitivity="restricted",
        chunk_text="Rahul Aadhaar identity proof issued by UIDAI.",
        checksum="aadhaar-vector-noise",
    )
    service = DocumentRetrievalService(
        db=db,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            chunk_ids=[resume_chunk.id, aadhaar_chunk.id]
        ),
    )

    results = service.search_hybrid(
        query="send me my latest resume",
        user_id=1,
        limit=5,
    )

    assert [result.document.id for result in results] == [resume_document.id]
    assert "vector" in results[0].sources


def test_document_retrieval_prefers_lexical_match_over_wrong_vector_type() -> None:
    db = create_session()
    create_user(db)
    certificate_document, _certificate_chunk = create_document_with_chunk(
        db,
        title="KLH Hackathon",
        document_type="other",
        sensitivity="medium",
        chunk_text="KLH Hackathon participation document.",
        checksum="klh-hackathon",
    )
    _aadhaar_document, aadhaar_chunk = create_document_with_chunk(
        db,
        title="Rahul Aadhaar",
        document_type="identity",
        sensitivity="restricted",
        chunk_text="Rahul Aadhaar identity proof issued by UIDAI.",
        checksum="aadhaar-wrong-vector",
    )
    service = DocumentRetrievalService(
        db=db,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            chunk_ids=[aadhaar_chunk.id]
        ),
    )

    results = service.search_hybrid(
        query="send me my KL University certificate",
        user_id=1,
        limit=5,
    )

    assert results
    assert results[0].document.id == certificate_document.id
    assert all(result.document.id != _aadhaar_document.id for result in results)


def test_document_retrieval_returns_empty_for_missing_specific_type() -> None:
    db = create_session()
    create_user(db)
    _certificate_document, certificate_chunk = create_document_with_chunk(
        db,
        title="Qualcomm AI Upskilling Certificate",
        document_type="certificate",
        sensitivity="medium",
        chunk_text="Qualcomm AI upskilling certificate for Rahul.",
        checksum="qualcomm-certificate-vector-noise",
    )
    service = DocumentRetrievalService(
        db=db,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            chunk_ids=[certificate_chunk.id]
        ),
    )

    results = service.search_hybrid(
        query="send me my aadhaar",
        user_id=1,
        limit=5,
    )

    assert results == []
