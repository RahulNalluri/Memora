from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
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


class OCRDependencyMissingError(DocumentExtractionError):
    pass


class OCRProcessingError(DocumentExtractionError):
    pass


@dataclass(frozen=True, slots=True)
class DocumentExtractionConfig:
    max_file_size_bytes: int = 25 * 1024 * 1024
    enable_ocr_fallback: bool = True
    max_ocr_pdf_pages: int = 10
    ocr_render_scale: float = 2.0
    image_extensions: set[str] = field(
        default_factory=lambda: {".jpg", ".jpeg", ".png", ".webp"}
    )
    tesseract_cmd: str | None = None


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

        if suffix in self.config.image_extensions:
            return self._extract_image_with_ocr(resolved_path)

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

        if extracted_sections:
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

        if not self.config.enable_ocr_fallback:
            raise EmptyDocumentExtractionError(
                "No text could be extracted. If this is a scanned PDF/image, "
                "OCR is required."
            )

        return self._extract_pdf_with_ocr(
            file_path=file_path,
            page_count=len(reader.pages),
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

    def _extract_image_with_ocr(self, file_path: Path) -> DocumentExtractionResult:
        if not self.config.enable_ocr_fallback:
            raise OCRRequiredDocumentError(
                "Image document extraction requires OCR, but OCR fallback is disabled."
            )

        text = self._ocr_image_file(file_path)

        return self._result_or_empty_error(
            extracted_text=text,
            page_count=1,
            pages=[
                DocumentExtractedPage(
                    page_number=1,
                    text=text.strip(),
                )
            ],
            metadata={
                "extractor": "pytesseract",
                "ocr_used": True,
                "supports_page_metadata": True,
                "source_type": "image",
            },
        )

    def _extract_pdf_with_ocr(
        self,
        *,
        file_path: Path,
        page_count: int,
    ) -> DocumentExtractionResult:
        pages: list[DocumentExtractedPage] = []
        extracted_sections: list[str] = []
        rendered_page_count = min(page_count, self.config.max_ocr_pdf_pages)

        for page_number, image_bytes in self._render_pdf_pages_for_ocr(
            file_path=file_path,
            max_pages=rendered_page_count,
        ):
            page_text = self._ocr_image_bytes(image_bytes).strip()

            if not page_text:
                continue

            pages.append(
                DocumentExtractedPage(
                    page_number=page_number,
                    text=page_text,
                )
            )
            extracted_sections.append(f"[Page {page_number}]\n{page_text}")

        return self._result_or_empty_error(
            extracted_text="\n\n".join(extracted_sections),
            page_count=page_count,
            pages=pages,
            metadata={
                "extractor": "pypdf+pymupdf+pytesseract",
                "ocr_used": True,
                "supports_page_metadata": True,
                "source_type": "pdf",
                "ocr_page_limit": self.config.max_ocr_pdf_pages,
                "ocr_pages_processed": rendered_page_count,
                "note": (
                    "OCR fallback was used because normal PDF text extraction "
                    "returned no selectable text."
                ),
            },
        )

    def _render_pdf_pages_for_ocr(
        self,
        *,
        file_path: Path,
        max_pages: int,
    ):
        try:
            import fitz
        except ImportError as error:
            raise OCRDependencyMissingError(
                "PDF OCR fallback requires PyMuPDF. Install it with: "
                "python -m pip install PyMuPDF"
            ) from error

        try:
            pdf_document = fitz.open(str(file_path))
        except Exception as error:
            raise OCRProcessingError("PDF could not be rendered for OCR.") from error

        try:
            matrix = fitz.Matrix(
                self.config.ocr_render_scale,
                self.config.ocr_render_scale,
            )

            for page_index in range(min(len(pdf_document), max_pages)):
                page = pdf_document.load_page(page_index)
                pixmap = page.get_pixmap(matrix=matrix, alpha=False)
                yield page_index + 1, pixmap.tobytes("png")
        finally:
            pdf_document.close()

    def _ocr_image_file(self, file_path: Path) -> str:
        try:
            from PIL import Image
        except ImportError as error:
            raise OCRDependencyMissingError(
                "Image OCR requires Pillow."
            ) from error

        try:
            with Image.open(file_path) as image:
                return self._ocr_image(image)
        except DocumentExtractionError:
            raise
        except Exception as error:
            raise OCRProcessingError("Image OCR failed.") from error

    def _ocr_image_bytes(self, image_bytes: bytes) -> str:
        try:
            from PIL import Image
        except ImportError as error:
            raise OCRDependencyMissingError(
                "PDF OCR requires Pillow."
            ) from error

        try:
            with Image.open(BytesIO(image_bytes)) as image:
                return self._ocr_image(image)
        except DocumentExtractionError:
            raise
        except Exception as error:
            raise OCRProcessingError("PDF page OCR failed.") from error

    def _ocr_image(self, image) -> str:
        try:
            import pytesseract
            from pytesseract import TesseractNotFoundError
        except ImportError as error:
            raise OCRDependencyMissingError(
                "OCR requires pytesseract. Install it with: "
                "python -m pip install pytesseract"
            ) from error

        if self.config.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self.config.tesseract_cmd

        try:
            return pytesseract.image_to_string(image)
        except TesseractNotFoundError as error:
            raise OCRDependencyMissingError(
                "Tesseract OCR executable was not found. Install Tesseract "
                "and add it to PATH, or configure tesseract_cmd."
            ) from error
        except Exception as error:
            raise OCRProcessingError("Tesseract OCR failed.") from error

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
