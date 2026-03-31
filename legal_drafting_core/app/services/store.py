"""In-memory repository used by the MVP for fast local iteration."""

from __future__ import annotations

from collections import defaultdict
from threading import RLock

from app.models.schemas import DocumentChunk, DraftOutput, MatterBrief, UploadedFileRecord


class InMemoryStore:
    """Thread-safe in-memory store for files, chunks, matters, and drafts."""

    def __init__(self) -> None:
        self._lock = RLock()
        self.files: dict[str, UploadedFileRecord] = {}
        self.chunks_by_file: dict[str, list[DocumentChunk]] = defaultdict(list)
        self.matters: dict[str, MatterBrief] = {}
        self.drafts_by_matter: dict[str, DraftOutput] = {}
        self.hash_index: dict[str, str] = {}

    def save_file(
        self,
        file_record: UploadedFileRecord,
        chunks: list[DocumentChunk],
    ) -> None:
        """Persist uploaded file metadata and related chunks."""
        with self._lock:
            self.files[file_record.id] = file_record
            self.chunks_by_file[file_record.id] = chunks
            # Keep first-seen file id as canonical duplicate target.
            self.hash_index.setdefault(file_record.sha256, file_record.id)

    def get_file(self, file_id: str) -> UploadedFileRecord | None:
        """Return file metadata by id."""
        with self._lock:
            return self.files.get(file_id)

    def get_chunks_for_file(self, file_id: str) -> list[DocumentChunk]:
        """Return chunk list for a file id."""
        with self._lock:
            return list(self.chunks_by_file.get(file_id, []))

    def save_matter(self, matter: MatterBrief) -> None:
        """Persist matter brief."""
        with self._lock:
            self.matters[matter.matter_id] = matter

    def get_matter(self, matter_id: str) -> MatterBrief | None:
        """Return matter by id."""
        with self._lock:
            return self.matters.get(matter_id)

    def save_draft(self, draft: DraftOutput) -> None:
        """Persist latest draft for a matter."""
        with self._lock:
            self.drafts_by_matter[draft.matter_id] = draft

    def get_draft_for_matter(self, matter_id: str) -> DraftOutput | None:
        """Return latest draft for a matter."""
        with self._lock:
            return self.drafts_by_matter.get(matter_id)
