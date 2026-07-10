from backend.app.services.document_classification import (
    DocumentTypeDetectionService,
)


def test_document_type_detection_identifies_resume() -> None:
    service = DocumentTypeDetectionService()

    result = service.detect_document_type(
        title="Rahul Resume Latest AI",
        file_name="rahul-resume.pdf",
        extracted_text="Work experience, education, skills, projects, certifications.",
    )

    assert result.document_type == "resume"
    assert result.confidence >= 0.9


def test_document_type_detection_identifies_aadhaar_as_identity() -> None:
    service = DocumentTypeDetectionService()

    result = service.detect_document_type(
        title="Rahul Aadhaar",
        file_name="rahul-aadhaar.pdf",
        extracted_text="Government of India Aadhaar UIDAI proof of identity.",
    )

    assert result.document_type == "identity"
    assert result.confidence >= 0.9


def test_document_type_detection_identifies_income_certificate() -> None:
    service = DocumentTypeDetectionService()

    result = service.detect_document_type(
        title="Navya Income Certificate",
        file_name="income-certificate.pdf",
        extracted_text="Annual income certificate issued by the revenue department.",
    )

    assert result.document_type == "income_certificate"


def test_document_type_detection_falls_back_to_other() -> None:
    service = DocumentTypeDetectionService()

    result = service.detect_document_type(
        title="Personal Notes",
        file_name="notes.txt",
        extracted_text="A short personal note without document category terms.",
    )

    assert result.document_type == "other"
    assert result.confidence == 0.0
