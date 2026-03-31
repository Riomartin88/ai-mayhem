"""Document parser abstraction with OCR fallback hooks."""

from __future__ import annotations

import io
import mimetypes
import re
from abc import ABC, abstractmethod
from typing import Protocol

from docx import Document

from app.models.schemas import ParsedDocument, ParsedPage


class OCREngineProtocol(Protocol):
    """Contract for OCR engines that return extracted text."""

    def extract_text(self, content: bytes, mime_type: str) -> str:
        """Extract OCR text from binary content."""


class NoopOCREngine:
    """No-op OCR engine for local MVP and tests."""

    def extract_text(self, content: bytes, mime_type: str) -> str:
        """Return empty string in no-op mode."""
        _ = content
        _ = mime_type
        return ""


class BaseParser(ABC):
    """Base parser contract for different MIME/file types."""

    parser_name: str = "base"

    @abstractmethod
    def parse(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        """Parse bytes into normalized page/text output."""


class TextParser(BaseParser):
    """UTF-8 text parser for plain text files."""

    parser_name = "text_parser"

    def parse(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        _ = filename
        _ = mime_type
        text = content.decode("utf-8", errors="ignore")
        return ParsedDocument(
            parser_name=self.parser_name,
            text=text,
            pages=[ParsedPage(page_number=1, text=text)],
        )


class DocxParser(BaseParser):
    """DOCX parser using python-docx."""

    parser_name = "docx_parser"

    def parse(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        _ = filename
        _ = mime_type
        warnings: list[str] = []
        try:
            doc = Document(io.BytesIO(content))
            paragraphs = [paragraph.text.strip() for paragraph in doc.paragraphs if paragraph.text.strip()]
            text = "\n".join(paragraphs)
            return ParsedDocument(
                parser_name=self.parser_name,
                text=text,
                pages=[ParsedPage(page_number=1, text=text)],
                warnings=warnings,
            )
        except Exception:
            return ParsedDocument(
                parser_name=self.parser_name,
                text="",
                pages=[],
                warnings=["DOCX parser failed to read content."],
            )


class PdfParser(BaseParser):
    """PDF parser placeholder with OCR fallback integration."""

    parser_name = "pdf_parser_placeholder"

    def __init__(self, ocr_engine: OCREngineProtocol) -> None:
        self.ocr_engine = ocr_engine

    def parse(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        _ = filename
        _ = mime_type
        warnings = [
            "PDF text extraction adapter placeholder in use. "
            "Integrate robust PDF parser for production.",
        ]
        fallback_text = _decode_if_mostly_printable(content)
        if fallback_text.strip():
            return ParsedDocument(
                parser_name=self.parser_name,
                text=fallback_text,
                pages=[ParsedPage(page_number=1, text=fallback_text)],
                warnings=warnings,
            )

        ocr_text = self.ocr_engine.extract_text(content=content, mime_type="application/pdf")
        ocr_succeeded = bool(ocr_text.strip())
        if not ocr_succeeded:
            warnings.append("OCR fallback could not extract text from PDF.")

        return ParsedDocument(
            parser_name=self.parser_name,
            text=ocr_text,
            pages=[ParsedPage(page_number=1, text=ocr_text)] if ocr_succeeded else [],
            ocr_attempted=True,
            ocr_succeeded=ocr_succeeded,
            warnings=warnings,
        )


class ImageParser(BaseParser):
    """Image parser backed by OCR abstraction."""

    parser_name = "image_ocr_parser_placeholder"

    def __init__(self, ocr_engine: OCREngineProtocol) -> None:
        self.ocr_engine = ocr_engine

    def parse(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        _ = filename
        ocr_text = self.ocr_engine.extract_text(content=content, mime_type=mime_type)
        ocr_succeeded = bool(ocr_text.strip())
        warnings: list[str] = []
        if not ocr_succeeded:
            warnings.append("OCR engine placeholder could not extract image text.")
        return ParsedDocument(
            parser_name=self.parser_name,
            text=ocr_text,
            pages=[ParsedPage(page_number=1, text=ocr_text)] if ocr_succeeded else [],
            ocr_attempted=True,
            ocr_succeeded=ocr_succeeded,
            warnings=warnings,
        )


class GenericBinaryParser(BaseParser):
    """Generic parser that attempts safe decode from binary payloads."""

    parser_name = "generic_binary_parser"

    def parse(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        _ = filename
        _ = mime_type
        text = _decode_if_mostly_printable(content)
        warnings: list[str] = []
        if not text.strip():
            warnings.append("No extractable text detected in generic binary parser.")
        return ParsedDocument(
            parser_name=self.parser_name,
            text=text,
            pages=[ParsedPage(page_number=1, text=text)] if text else [],
            warnings=warnings,
        )


class DocumentParserService:
    """Parser router that dispatches to type-specific parser implementations."""

    def __init__(self, ocr_engine: OCREngineProtocol | None = None) -> None:
        self.ocr_engine = ocr_engine or NoopOCREngine()
        self.text_parser = TextParser()
        self.docx_parser = DocxParser()
        self.pdf_parser = PdfParser(self.ocr_engine)
        self.image_parser = ImageParser(self.ocr_engine)
        self.generic_parser = GenericBinaryParser()

    def detect_mime_type(self, filename: str, provided_mime: str | None) -> str:
        """Detect MIME type from upload metadata and filename extension."""
        if provided_mime and "/" in provided_mime:
            return provided_mime.lower()
        guessed = mimetypes.guess_type(filename)[0]
        return (guessed or "application/octet-stream").lower()

    def parse_document(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        """Parse uploaded document into normalized text and page payloads."""
        lowered = mime_type.lower()
        extension = _file_extension(filename)
        parser = self._select_parser(lowered, extension)
        return parser.parse(content=content, filename=filename, mime_type=lowered)

    def _select_parser(self, mime_type: str, extension: str) -> BaseParser:
        """Choose parser by MIME with extension fallback."""
        if mime_type.startswith("text/") or extension in {".txt"}:
            return self.text_parser
        if mime_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or extension == ".docx":
            return self.docx_parser
        if mime_type == "application/pdf" or extension == ".pdf":
            return self.pdf_parser
        if mime_type in {"image/jpeg", "image/png", "image/webp"} or extension in {".jpg", ".jpeg", ".png", ".webp"}:
            return self.image_parser
        return self.generic_parser


def _decode_if_mostly_printable(content: bytes) -> str:
    """Decode bytes if resulting text appears mostly printable."""
    decoded = content.decode("utf-8", errors="ignore")
    if not decoded:
        return ""
    normalized = re.sub(r"\s+", " ", decoded).strip()
    if not normalized:
        return ""
    printable_count = sum(1 for char in normalized if char.isprintable() or char.isspace())
    if (printable_count / len(normalized)) < 0.9:
        return ""
    return normalized


def _file_extension(filename: str) -> str:
    """Return normalized lowercase extension."""
    match = re.search(r"(\.[A-Za-z0-9]+)$", filename)
    return match.group(1).lower() if match else ""

