from backend.app.services.document_keywords import DocumentKeywordService


def test_document_keywords_filter_common_ocr_noise() -> None:
    service = DocumentKeywordService()

    result = service.extract_keywords(
        title="Rahul Aadhaar",
        file_name="rahul-aadhar.pdf",
        document_type="identity",
        owner_name="Rahul",
        extracted_text=(
            "Government of India AADHAAR UIDAI identity proof. "
            "wor se d0h veeco erded mm cs0 app maadhaar qr po dob "
            "Aadhaar number holder."
        ),
    )

    assert "aadhaar" in result.keywords
    assert "uidai" in result.keywords
    assert "identity" in result.keywords
    assert "qr" in result.keywords
    assert "dob" in result.keywords
    assert "government" not in result.keywords
    assert "india" not in result.keywords
    assert "proof" not in result.keywords
    assert "app" not in result.keywords
    assert "wor" not in result.keywords
    assert "d0h" not in result.keywords
    assert "se" not in result.keywords
    assert "veeco" not in result.keywords
    assert "erded" not in result.keywords


def test_document_keywords_preserve_known_short_domain_terms() -> None:
    service = DocumentKeywordService()

    result = service.extract_keywords(
        title="PAN Card",
        file_name="pan-card.pdf",
        document_type="identity",
        extracted_text="PAN QR DOB PO tax identity proof.",
    )

    assert "pan" in result.keywords
    assert "qr" in result.keywords
    assert "dob" in result.keywords
    assert "po" in result.keywords
    assert "tax" in result.keywords
