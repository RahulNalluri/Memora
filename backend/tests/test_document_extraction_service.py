from pathlib import Path

import pytest

from backend.app.services.document_extraction import (
    DocumentExtractionConfig,
    DocumentExtractionService,
    DocumentFileTooLargeError,
    EmptyDocumentExtractionError,
    OCRRequiredDocumentError,
)


def test_extract_txt_returns_text_and_metadata(tmp_path: Path) -> None:
    file_path = tmp_path / "aadhaar.txt"
    file_path.write_text(
        "Rahul Aadhaar identity proof.",
        encoding="utf-8",
    )
    service = DocumentExtractionService()

    result = service.extract_file(file_path)

    assert result.extracted_text == "Rahul Aadhaar identity proof."
    assert result.page_count is None
    assert result.pages == []
    assert result.metadata == {
        "extractor": "txt",
        "ocr_used": False,
        "supports_page_metadata": False,
    }


def test_extract_rejects_large_file(tmp_path: Path) -> None:
    file_path = tmp_path / "large.txt"
    file_path.write_text("large file", encoding="utf-8")
    service = DocumentExtractionService(
        config=DocumentExtractionConfig(max_file_size_bytes=1)
    )

    with pytest.raises(DocumentFileTooLargeError):
        service.extract_file(file_path)


def test_extract_image_uses_ocr_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file_path = tmp_path / "aadhaar.png"
    file_path.write_bytes(b"fake image bytes")
    service = DocumentExtractionService()

    monkeypatch.setattr(
        service,
        "_ocr_image_file",
        lambda _file_path: "Rahul Aadhaar OCR text",
    )

    result = service.extract_file(file_path)

    assert result.extracted_text == "Rahul Aadhaar OCR text"
    assert result.page_count == 1
    assert result.pages is not None
    assert result.pages[0].page_number == 1
    assert result.metadata is not None
    assert result.metadata["ocr_used"] is True
    assert result.metadata["source_type"] == "image"


def test_extract_image_rejects_when_ocr_disabled(tmp_path: Path) -> None:
    file_path = tmp_path / "aadhaar.png"
    file_path.write_bytes(b"fake image bytes")
    service = DocumentExtractionService(
        config=DocumentExtractionConfig(enable_ocr_fallback=False)
    )

    with pytest.raises(OCRRequiredDocumentError):
        service.extract_file(file_path)


def test_extract_pdf_falls_back_to_ocr_when_no_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pypdf import PdfWriter

    file_path = tmp_path / "scanned.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)

    with file_path.open("wb") as file:
        writer.write(file)

    service = DocumentExtractionService()

    monkeypatch.setattr(
        service,
        "_render_pdf_pages_for_ocr",
        lambda file_path, max_pages: [(1, b"fake image bytes")],
    )
    monkeypatch.setattr(
        service,
        "_ocr_image_bytes",
        lambda _image_bytes: "Rahul Aadhaar OCR text",
    )

    result = service.extract_file(file_path)

    assert result.extracted_text == "[Page 1]\nRahul Aadhaar OCR text"
    assert result.page_count == 1
    assert result.pages is not None
    assert result.pages[0].text == "Rahul Aadhaar OCR text"
    assert result.metadata is not None
    assert result.metadata["ocr_used"] is True
    assert result.metadata["source_type"] == "pdf"


def test_extract_pdf_raises_empty_when_ocr_disabled(tmp_path: Path) -> None:
    from pypdf import PdfWriter

    file_path = tmp_path / "scanned.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)

    with file_path.open("wb") as file:
        writer.write(file)

    service = DocumentExtractionService(
        config=DocumentExtractionConfig(enable_ocr_fallback=False)
    )

    with pytest.raises(EmptyDocumentExtractionError):
        service.extract_file(file_path)
