from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


class DocumentExtractionError(Exception):
    pass


class UnsupportedDocumentFileTypeError(DocumentExtractionError):
    pass


class EmptyDocumentExtractionError(DocumentExtractionError):
    pass


class DocumentFileTooLargeError(DocumentExtractionError):
    pass


class PasswordProtectedDocumentError(DocumentExtractionError):
    pass


class OCRRequiredDocumentError(DocumentExtractionError):
    pass


@dataclass(frozen=True, slots=True)
class DocumentExtractionConfig:
    max_file_size_bytes: int = 25 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class DocumentExtractedPage:
    page_number: int
    text: str


@dataclass(frozen=True, slots=True)
class DocumentExtractionResult:
    extracted_text: str
    page_count: int | None = None
    pages: list[DocumentExtractedPage] | None = None
    metadata: dict[str, Any] | None = None


class DocumentExtractionService:
    def __init__(
        self,
        config: DocumentExtractionConfig | None = None,
    ) -> None:
        self.config = config or DocumentExtractionConfig()

    def extract_file(self, file_path: str | Path) -> DocumentExtractionResult:
        resolved_path = Path(file_path).expanduser().resolve()

        if not resolved_path.exists():
            raise DocumentExtractionError(
                f"Document file not found: {resolved_path}"
            )

        if not resolved_path.is_file():
            raise DocumentExtractionError(
                f"Document path is not a file: {resolved_path}"
            )

        self._validate_file_size(resolved_path)

        suffix = resolved_path.suffix.lower()

        if suffix == ".txt":
            return self._extract_txt(resolved_path)

        if suffix == ".pdf":
            return self._extract_pdf(resolved_path)

        if suffix == ".docx":
            return self._extract_docx(resolved_path)

        if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
            raise OCRRequiredDocumentError(
                "Image document extraction requires OCR, which is not enabled yet."
            )

        raise UnsupportedDocumentFileTypeError(
            "Unsupported document file type. Supported types: PDF, TXT, DOCX. "
            "Images require OCR support."
        )

    def _extract_txt(self, file_path: Path) -> DocumentExtractionResult:
        text = file_path.read_text(encoding="utf-8", errors="ignore")

        return self._result_or_empty_error(
            extracted_text=text,
            page_count=None,
            pages=None,
            metadata={
                "extractor": "txt",
                "ocr_used": False,
                "supports_page_metadata": False,
            },
        )

    def _extract_pdf(self, file_path: Path) -> DocumentExtractionResult:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(str(file_path))
        except PdfReadError as error:
            raise DocumentExtractionError(
                "PDF could not be read. The file may be corrupt or unsupported."
            ) from error

        if reader.is_encrypted:
            raise PasswordProtectedDocumentError(
                "Password-protected PDFs are not supported yet."
            )

        pages: list[DocumentExtractedPage] = []
        extracted_sections: list[str] = []

        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            cleaned_text = page_text.strip()

            if not cleaned_text:
                continue

            pages.append(
                DocumentExtractedPage(
                    page_number=page_number,
                    text=cleaned_text,
                )
            )
            extracted_sections.append(
                f"[Page {page_number}]\n{cleaned_text}"
            )

        return self._result_or_empty_error(
            extracted_text="\n\n".join(extracted_sections),
            page_count=len(reader.pages),
            pages=pages,
            metadata={
                "extractor": "pypdf",
                "ocr_used": False,
                "supports_page_metadata": True,
                "note": (
                    "pypdf extraction may be weak for scanned PDFs, tables, "
                    "or complex layouts."
                ),
            },
        )

    def _extract_docx(self, file_path: Path) -> DocumentExtractionResult:
        try:
            from docx import Document as DocxDocument
        except ImportError as error:
            raise UnsupportedDocumentFileTypeError(
                "DOCX extraction requires python-docx."
            ) from error

        document = DocxDocument(str(file_path))
        blocks: list[str] = []

        for paragraph in document.paragraphs:
            text = paragraph.text.strip()

            if text:
                blocks.append(text)

        for table_index, table in enumerate(document.tables, start=1):
            table_rows: list[str] = []

            for row in table.rows:
                cells = [
                    " ".join(cell.text.split())
                    for cell in row.cells
                    if " ".join(cell.text.split())
                ]

                if cells:
                    table_rows.append(" | ".join(cells))

            if table_rows:
                blocks.append(
                    f"[Table {table_index}]\n" + "\n".join(table_rows)
                )

        return self._result_or_empty_error(
            extracted_text="\n\n".join(blocks),
            page_count=None,
            pages=None,
            metadata={
                "extractor": "python-docx",
                "ocr_used": False,
                "supports_page_metadata": False,
                "table_count": len(document.tables),
            },
        )

    def _validate_file_size(self, file_path: Path) -> None:
        file_size = file_path.stat().st_size

        if file_size > self.config.max_file_size_bytes:
            raise DocumentFileTooLargeError(
                "Document file is too large for synchronous extraction."
            )

    def _result_or_empty_error(
        self,
        *,
        extracted_text: str,
        page_count: int | None,
        pages: list[DocumentExtractedPage] | None,
        metadata: dict[str, Any],
    ) -> DocumentExtractionResult:
        cleaned_text = extracted_text.strip()

        if not cleaned_text:
            raise EmptyDocumentExtractionError(
                "No text could be extracted. If this is a scanned PDF/image, "
                "OCR is required."
            )

        return DocumentExtractionResult(
            extracted_text=cleaned_text,
            page_count=page_count,
            pages=pages or [],
            metadata=metadata,
        )