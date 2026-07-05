from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.db.models.document import Document
from backend.app.db.models.user import User


def create_session() -> Session:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)

    session_factory = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    return session_factory()


def create_user(db: Session) -> User:
    user = User(
        id=1,
        email="admin@memora.local",
        display_name="Admin",
        role="admin",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_document_table_can_store_document() -> None:
    db = create_session()
    create_user(db)

    document = Document(
        user_id=1,
        title="Rahul Aadhar Card",
        normalized_title="rahul aadhar card",
        document_type="identity",
        owner_name="Rahul",
        normalized_owner_name="rahul",
        file_name="rahul-aadhar.pdf",
        file_path="storage/documents/rahul-aadhar.pdf",
        mime_type="application/pdf",
        file_size=1024,
        checksum="abc123",
        keywords=["aadhar", "identity"],
        summary="Identity document.",
    )

    db.add(document)
    db.commit()
    db.refresh(document)

    assert document.id is not None
    assert document.status == "active"
    assert document.keywords == ["aadhar", "identity"]


def test_document_rejects_invalid_document_type() -> None:
    db = create_session()
    create_user(db)

    document = Document(
        user_id=1,
        title="Unknown",
        normalized_title="unknown",
        document_type="bad_type",
        file_name="unknown.pdf",
        file_path="storage/documents/unknown.pdf",
        mime_type="application/pdf",
        file_size=100,
        keywords=[],
    )

    db.add(document)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return

    raise AssertionError("Invalid document_type should fail.")


def test_document_rejects_negative_file_size() -> None:
    db = create_session()
    create_user(db)

    document = Document(
        user_id=1,
        title="Document",
        normalized_title="document",
        document_type="other",
        file_name="document.pdf",
        file_path="storage/documents/document.pdf",
        mime_type="application/pdf",
        file_size=-1,
        keywords=[],
    )

    db.add(document)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return

    raise AssertionError("Negative file_size should fail.")


def test_document_archive_state_requires_archived_at() -> None:
    db = create_session()
    create_user(db)

    document = Document(
        user_id=1,
        title="Archived Document",
        normalized_title="archived document",
        document_type="other",
        file_name="archived.pdf",
        file_path="storage/documents/archived.pdf",
        mime_type="application/pdf",
        file_size=100,
        status="archived",
        archived_at=None,
        keywords=[],
    )

    db.add(document)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return

    raise AssertionError("Archived document without archived_at should fail.")


def test_document_rejects_duplicate_checksum_for_same_user() -> None:
    db = create_session()
    create_user(db)

    first_document = Document(
        user_id=1,
        title="First",
        normalized_title="first",
        document_type="identity",
        file_name="first.pdf",
        file_path="storage/documents/first.pdf",
        mime_type="application/pdf",
        file_size=100,
        checksum="same-checksum",
        keywords=[],
    )
    second_document = Document(
        user_id=1,
        title="Second",
        normalized_title="second",
        document_type="identity",
        file_name="second.pdf",
        file_path="storage/documents/second.pdf",
        mime_type="application/pdf",
        file_size=200,
        checksum="same-checksum",
        keywords=[],
    )

    db.add(first_document)
    db.commit()

    db.add(second_document)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return

    raise AssertionError("Duplicate checksum for same user should fail.")