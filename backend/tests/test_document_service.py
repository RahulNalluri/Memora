from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Conversation, Memory, Message
from backend.app.schemas.document import DocumentSearchQuery, DocumentUpdateRequest
from backend.app.services.document import (
    DocumentNotFoundError,
    DocumentService,
    DocumentSourceNotFoundError,
    DuplicateDocumentError,
    InvalidDocumentDataError,
    InvalidDocumentStateTransitionError,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    testing_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = testing_session()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def aware_datetime(
    day: int = 5,
    hour: int = 9,
) -> datetime:
    return datetime(2026, 7, day, hour, 0, tzinfo=UTC)


def create_document(
    service: DocumentService,
    *,
    title: str = "Rahul Aadhar Card",
    document_type: str = "identity",
    owner_name: str | None = "Rahul",
    file_name: str = "rahul-aadhar.pdf",
    file_extension: str = "pdf",
    file_path: str = "storage/documents/rahul-aadhar.pdf",
    mime_type: str = "application/pdf",
    file_size: int = 1024,
    checksum: str = "checksum-123",
    summary: str | None = "Rahul identity document.",
    extracted_text: str | None = "Aadhar identity Rahul",
    keywords: list[str] | None = None,
    expires_at: datetime | None = None,
    **overrides,
):
    values = {
        "title": title,
        "document_type": document_type,
        "owner_name": owner_name,
        "file_name": file_name,
        "file_extension": file_extension,
        "file_path": file_path,
        "mime_type": mime_type,
        "file_size": file_size,
        "checksum": checksum,
        "summary": summary,
        "extracted_text": extracted_text,
        "keywords": keywords or ["aadhar", "identity"],
        "expires_at": expires_at,
        "user_id": 1,
    }
    values.update(overrides)

    return service.create_document(**values)


def create_source_records(db_session: Session) -> tuple[Message, Memory]:
    conversation = Conversation(
        user_id=1,
        title="Document upload",
    )
    db_session.add(conversation)
    db_session.flush()

    message = Message(
        user_id=1,
        conversation_id=conversation.id,
        role="user",
        content="Remember my aadhar card.",
    )
    db_session.add(message)
    db_session.flush()

    memory = Memory(
        user_id=1,
        source_message_id=message.id,
        raw_input="Remember my aadhar card.",
        summary="Rahul uploaded an aadhar card.",
        intent="store_document",
        memory_type="document",
        importance_score=8,
        confidence_score=0.95,
        should_store=True,
        is_active=True,
    )
    db_session.add(memory)
    db_session.commit()
    db_session.refresh(message)
    db_session.refresh(memory)

    return message, memory


def test_create_document_normalizes_and_saves_data(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)

    document = create_document(
        service,
        title="  Rahul   Aadhar Card ",
        owner_name=" Rahul ",
        checksum=" ABC123 ",
        keywords=["Aadhar", " identity ", "aadhar"],
    )

    assert document.id is not None
    assert document.title == "Rahul Aadhar Card"
    assert document.normalized_title == "rahul aadhar card"
    assert document.owner_name == "Rahul"
    assert document.normalized_owner_name == "rahul"
    assert document.checksum == "abc123"
    assert document.status == "active"
    assert document.processing_status == "pending"
    assert document.keywords == ["aadhar", "identity"]


def test_create_document_rejects_duplicate_checksum(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    create_document(service)

    with pytest.raises(DuplicateDocumentError):
        create_document(
            service,
            title="Duplicate",
            file_name="duplicate.pdf",
            file_path="storage/documents/duplicate.pdf",
            checksum="checksum-123",
        )


def test_create_document_rejects_invalid_mime_type(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)

    with pytest.raises(InvalidDocumentDataError):
        create_document(
            service,
            mime_type="application/x-msdownload",
        )


def test_create_document_links_source_records(
    db_session: Session,
) -> None:
    message, memory = create_source_records(db_session)
    service = DocumentService(db=db_session)

    document = create_document(
        service,
        source_message_id=message.id,
        source_memory_id=memory.id,
    )

    assert document.source_message_id == message.id
    assert document.source_memory_id == memory.id


def test_create_document_rejects_missing_source_message(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)

    with pytest.raises(
        DocumentSourceNotFoundError,
        match="Source message not found",
    ):
        create_document(
            service,
            source_message_id=999,
        )


def test_create_document_rejects_missing_source_memory(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)

    with pytest.raises(
        DocumentSourceNotFoundError,
        match="Source memory not found",
    ):
        create_document(
            service,
            source_memory_id=999,
        )


def test_create_document_rejects_missing_parent_document(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)

    with pytest.raises(
        DocumentNotFoundError,
        match="Parent document not found",
    ):
        create_document(
            service,
            parent_document_id=999,
        )


def test_get_document_is_scoped_by_user(db_session: Session) -> None:
    service = DocumentService(db=db_session)
    document = create_document(service)

    assert service.get_document(document_id=document.id, user_id=1) is not None
    assert service.get_document(document_id=document.id, user_id=999) is None


def test_list_documents_filters_by_owner_and_type(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    rahul_document = create_document(service)
    create_document(
        service,
        title="Navya Income Certificate",
        document_type="income_certificate",
        owner_name="Navya",
        file_name="navya-income.pdf",
        file_path="storage/documents/navya-income.pdf",
        checksum="checksum-456",
        keywords=["income", "certificate"],
    )

    documents = service.list_documents(
        query=DocumentSearchQuery(
            owner_name="Rahul",
            document_type="identity",
        ),
        user_id=1,
    )

    assert [document.id for document in documents] == [rahul_document.id]


def test_list_documents_searches_title_summary_and_text(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    aadhar = create_document(service)
    income = create_document(
        service,
        title="Navya Income Certificate",
        document_type="income_certificate",
        owner_name="Navya",
        file_name="navya-income.pdf",
        file_path="storage/documents/navya-income.pdf",
        checksum="checksum-456",
        summary="Income certificate for Navya.",
        extracted_text="Annual income proof",
        keywords=["income"],
    )

    aadhar_results = service.list_documents(
        query=DocumentSearchQuery(query="aadhar"),
        user_id=1,
    )
    income_results = service.list_documents(
        query=DocumentSearchQuery(query="income proof"),
        user_id=1,
    )

    assert aadhar_results[0].id == aadhar.id
    assert income_results[0].id == income.id


def test_find_best_match_returns_top_document(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    create_document(
        service,
        title="Navya Income Certificate",
        document_type="income_certificate",
        owner_name="Navya",
        file_name="navya-income.pdf",
        file_path="storage/documents/navya-income.pdf",
        checksum="checksum-456",
        summary="Income certificate for Navya.",
        keywords=["income"],
    )

    document = service.find_best_match(
        query="send me navya income certificate",
        owner_name="Navya",
        document_type="income_certificate",
        user_id=1,
    )

    assert document is not None
    assert document.title == "Navya Income Certificate"


def test_archive_and_restore_document(db_session: Session) -> None:
    service = DocumentService(db=db_session)
    document = create_document(service)

    archived = service.archive_document(
        document_id=document.id,
        user_id=1,
    )

    assert archived.status == "archived"
    assert archived.archived_at is not None

    restored = service.restore_document(
        document_id=document.id,
        user_id=1,
    )

    assert restored.status == "active"
    assert restored.archived_at is None


def test_update_document_routes_archive_and_restore(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    document = create_document(service)

    archived = service.update_document(
        document_id=document.id,
        request=DocumentUpdateRequest(action="archive"),
        user_id=1,
    )
    restored = service.update_document(
        document_id=document.id,
        request=DocumentUpdateRequest(action="restore"),
        user_id=1,
    )

    assert archived.id == document.id
    assert restored.status == "active"


def test_mark_processing_and_processed(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    document = create_document(service)

    processing = service.mark_processing(
        document_id=document.id,
        user_id=1,
    )

    assert processing.processing_status == "processing"
    assert processing.extraction_error is None

    processed = service.mark_processed(
        document_id=document.id,
        summary="Updated summary.",
        extracted_text="Updated extracted text",
        keywords=["Updated", "Document"],
        vector_document_id="vector-123",
        user_id=1,
    )

    assert processed.processing_status == "completed"
    assert processed.summary == "Updated summary."
    assert processed.extracted_text == "Updated extracted text"
    assert processed.keywords == ["updated", "document"]
    assert processed.vector_document_id == "vector-123"


def test_mark_processing_failed_requires_error(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    document = create_document(service)

    with pytest.raises(InvalidDocumentDataError):
        service.mark_processing_failed(
            document_id=document.id,
            extraction_error="   ",
            user_id=1,
        )

    failed = service.mark_processing_failed(
        document_id=document.id,
        extraction_error="OCR failed",
        user_id=1,
    )

    assert failed.processing_status == "failed"
    assert failed.extraction_error == "OCR failed"


def test_archived_document_cannot_be_processed(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    document = create_document(service)
    service.archive_document(document_id=document.id, user_id=1)

    with pytest.raises(InvalidDocumentStateTransitionError):
        service.mark_processing(document_id=document.id, user_id=1)


def test_list_versions_returns_parent_and_children(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    parent = create_document(
        service,
        title="Resume",
        document_type="resume",
        owner_name="Rahul",
        file_name="resume-v1.pdf",
        file_path="storage/documents/resume-v1.pdf",
        checksum="resume-v1",
        version=1,
    )
    child = create_document(
        service,
        title="Resume",
        document_type="resume",
        owner_name="Rahul",
        file_name="resume-v2.pdf",
        file_path="storage/documents/resume-v2.pdf",
        checksum="resume-v2",
        version=2,
        parent_document_id=parent.id,
    )

    versions = service.list_versions(
        document_id=child.id,
        user_id=1,
    )

    assert [document.id for document in versions] == [child.id, parent.id]


def test_list_expiring_documents(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)
    expiring = create_document(
        service,
        expires_at=datetime.now(UTC) + timedelta(days=10),
    )
    create_document(
        service,
        title="Long Valid Document",
        file_name="long-valid.pdf",
        file_path="storage/documents/long-valid.pdf",
        checksum="long-valid",
        expires_at=datetime.now(UTC) + timedelta(days=90),
    )

    documents = service.list_expiring_documents(
        within_days=30,
        user_id=1,
    )

    assert [document.id for document in documents] == [expiring.id]


def test_list_expiring_documents_rejects_negative_window(
    db_session: Session,
) -> None:
    service = DocumentService(db=db_session)

    with pytest.raises(InvalidDocumentDataError):
        service.list_expiring_documents(
            within_days=-1,
            user_id=1,
        )