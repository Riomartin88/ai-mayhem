"""Document ingestion service with parser abstraction and page-aware chunking."""

from __future__ import annotations

import hashlib
import logging
import re
from uuid import uuid4

from fastapi import HTTPException, UploadFile

from app.config import Settings
from app.models.schemas import (
    DocumentChunk,
    ParsedDocument,
    ParsedPage,
    UploadSummaryResponse,
    UploadedFileRecord,
)
from app.services.interfaces import IngestionServiceProtocol, ParserServiceProtocol
from app.services.store import InMemoryStore

LOGGER = logging.getLogger(__name__)


class IngestionService(IngestionServiceProtocol):
    """Handles file upload persistence, duplicate detection, and chunk creation."""

    def __init__(
        self,
        settings: Settings,
        store: InMemoryStore,
        parser: ParserServiceProtocol,
    ) -> None:
        self.settings = settings
        self.store = store
        self.parser = parser

    async def ingest_files(self, files: list[UploadFile]) -> UploadSummaryResponse:
        """Save uploaded files and produce chunked text records."""
        if not files:
            raise HTTPException(status_code=400, detail="At least one file is required.")
        if len(files) > self.settings.max_upload_files:
            raise HTTPException(
                status_code=400,
                detail=f"Maximum {self.settings.max_upload_files} files allowed per request.",
            )

        uploaded_records: list[UploadedFileRecord] = []
        warnings: list[str] = []
        duplicate_count = 0

        for file in files:
            content = await file.read()
            if len(content) > self.settings.max_file_size_mb * 1024 * 1024:
                raise HTTPException(
                    status_code=400,
                    detail=f"File '{file.filename}' exceeds max size of {self.settings.max_file_size_mb} MB.",
                )

            original_name = file.filename or "unnamed_file"
            safe_name = self._sanitize_filename(original_name)
            mime_type = self.parser.detect_mime_type(filename=original_name, provided_mime=file.content_type)
            sha256 = hashlib.sha256(content).hexdigest()
            duplicate_of = self.store.hash_index.get(sha256)
            is_duplicate = duplicate_of is not None
            if is_duplicate:
                duplicate_count += 1

            file_id = str(uuid4())
            stored_name = f"{file_id}_{safe_name}"
            stored_path = self.settings.upload_path / stored_name
            stored_path.write_bytes(content)

            parsed_document = self.parser.parse_document(
                content=content,
                filename=original_name,
                mime_type=mime_type,
            )
            chunks = self._chunk_text(
                file_id=file_id,
                file_name=original_name,
                parsed_document=parsed_document,
            )

            record_warnings = list(parsed_document.warnings)
            if is_duplicate and duplicate_of:
                record_warnings.append(f"Duplicate content detected (matches file_id={duplicate_of}).")

            file_record = UploadedFileRecord(
                id=file_id,
                original_name=original_name,
                stored_name=stored_name,
                stored_path=str(stored_path),
                mime_type=mime_type,
                size_bytes=len(content),
                sha256=sha256,
                is_duplicate=is_duplicate,
                duplicate_of_file_id=duplicate_of,
                page_count=len(parsed_document.pages) if parsed_document.pages else None,
                extracted_text_chars=len(parsed_document.text),
                chunk_count=len(chunks),
                parser_used=parsed_document.parser_name,
                ocr_attempted=parsed_document.ocr_attempted,
                ocr_succeeded=parsed_document.ocr_succeeded,
                warnings=record_warnings,
            )

            self.store.save_file(file_record=file_record, chunks=chunks)
            uploaded_records.append(file_record)
            warnings.extend(record_warnings)
            LOGGER.info(
                "Ingested file '%s' (%s bytes) into %s with %d chunks",
                file_record.original_name,
                file_record.size_bytes,
                file_record.id,
                len(chunks),
            )

        return UploadSummaryResponse(
            uploaded_files=uploaded_records,
            total_files=len(uploaded_records),
            duplicate_files=duplicate_count,
            warnings=warnings,
        )

    @staticmethod
    def _sanitize_filename(filename: str) -> str:
        """Sanitize filename for local storage safety."""
        sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", filename).strip("._")
        return sanitized or "uploaded_file"

    def _chunk_text(
        self,
        file_id: str,
        file_name: str,
        parsed_document: ParsedDocument,
    ) -> list[DocumentChunk]:
        """Create overlapping chunks with page-level evidence references."""
        chunk_size = self.settings.chunk_size
        overlap = max(0, min(self.settings.chunk_overlap, chunk_size - 1))
        chunks: list[DocumentChunk] = []
        chunk_index = 0
        pages = parsed_document.pages or []

        if not pages and parsed_document.text.strip():
            pages = [ParsedPage(page_number=1, text=parsed_document.text)]

        for page in pages:
            clean_text = page.text.replace("\x00", " ").strip()
            if not clean_text:
                continue

            start = 0
            while start < len(clean_text):
                end = min(len(clean_text), start + chunk_size)
                chunk_text = clean_text[start:end]
                chunks.append(
                    DocumentChunk(
                        file_id=file_id,
                        file_name=file_name,
                        page_number=page.page_number,
                        chunk_index=chunk_index,
                        text=chunk_text,
                        start_char=start,
                        end_char=end,
                        token_estimate=max(1, len(chunk_text) // 4),
                        metadata={"parser_name": parsed_document.parser_name},
                    )
                )
                chunk_index += 1
                if end == len(clean_text):
                    break
                start = end - overlap

        return chunks
