"""Service interface contracts for dependency inversion and testability."""

from __future__ import annotations

from typing import Any, Protocol

from fastapi import UploadFile
from pydantic import BaseModel

from app.models.schemas import (
    ContradictionItem,
    CreateMatterRequest,
    DocumentChunk,
    DraftOutput,
    DraftRequest,
    ExportArtifact,
    FollowUpQuestion,
    LLMExtractedMatter,
    MatterBrief,
    ParsedDocument,
    UploadSummaryResponse,
    ValidationReport,
)


class IngestionServiceProtocol(Protocol):
    """Contract for document ingestion and normalization services."""

    async def ingest_files(self, files: list[UploadFile]) -> UploadSummaryResponse:
        """Store uploaded files, extract text, and produce chunk records."""


class ParserServiceProtocol(Protocol):
    """Contract for parser abstraction layer."""

    def detect_mime_type(self, filename: str, provided_mime: str | None) -> str:
        """Resolve final MIME type for a file upload."""

    def parse_document(self, content: bytes, filename: str, mime_type: str) -> ParsedDocument:
        """Parse document bytes into normalized page/text outputs."""


class ExtractionServiceProtocol(Protocol):
    """Contract for extraction and matter-brief orchestration."""

    def create_matter_from_uploads(self, request: CreateMatterRequest) -> MatterBrief:
        """Build an evidence-linked matter brief from uploaded file ids."""

    def get_matter(self, matter_id: str) -> MatterBrief:
        """Fetch a matter brief by id."""

    def merge_followup_answers(self, matter_id: str, answers: dict[str, str]) -> MatterBrief:
        """Merge user answers into the matter brief."""


class LLMExtractionAdapterProtocol(Protocol):
    """Contract for extraction-specific LLM adapter."""

    def extract_initial_fields(
        self,
        chunks: list[DocumentChunk],
        *,
        case_type_hint: str | None = None,
        jurisdiction_hint: str | None = None,
        language_hint: str | None = None,
    ) -> LLMExtractedMatter:
        """Extract structured fields from chunk evidence."""


class RetrievalServiceProtocol(Protocol):
    """Contract for source-grounded retrieval over document chunks."""

    def retrieve_for_query(self, matter_id: str, query: str, top_k: int = 8) -> list[Any]:
        """Retrieve relevant chunks for a query from matter-linked evidence."""


class QuestionServiceProtocol(Protocol):
    """Contract for generating targeted follow-up questions."""

    def generate_questions(self, matter: MatterBrief) -> list[FollowUpQuestion]:
        """Generate critical/important/optional follow-up questions."""


class ContradictionServiceProtocol(Protocol):
    """Contract for contradiction detection over extracted matter data."""

    def detect(self, matter: MatterBrief) -> list[ContradictionItem]:
        """Detect contradictions across matter fields and evidence-grounded signals."""


class DraftingServiceProtocol(Protocol):
    """Contract for controlled template-based draft generation."""

    def generate_draft(self, matter: MatterBrief, request: DraftRequest) -> DraftOutput:
        """Generate a draft using structured matter data and template controls."""


class ValidationServiceProtocol(Protocol):
    """Contract for validating consistency and evidence coverage."""

    def validate_draft(self, matter: MatterBrief, draft: DraftOutput) -> ValidationReport:
        """Validate draft for placeholders, unsupported claims, and compliance."""


class ExportServiceProtocol(Protocol):
    """Contract for JSON/markdown/text/DOCX export generation."""

    def export_json(self, matter: MatterBrief, draft: DraftOutput | None = None) -> str:
        """Export matter packet as JSON content."""

    def export_json_artifact(self, matter: MatterBrief, draft: DraftOutput | None = None) -> ExportArtifact:
        """Persist and return JSON export artifact."""

    def export_markdown(self, matter: MatterBrief, draft: DraftOutput) -> ExportArtifact:
        """Persist and return markdown export artifact."""

    def export_docx(self, matter: MatterBrief, draft: DraftOutput) -> ExportArtifact:
        """Persist and return docx export artifact."""


class LLMServiceProtocol(Protocol):
    """Contract for provider-agnostic LLM operations."""

    def generate_text(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> str:
        """Generate plain text using configured provider."""

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
        **kwargs: Any,
    ) -> BaseModel:
        """Generate structured JSON output mapped to a response model."""

    def summarize(self, text: str, **kwargs: Any) -> str:
        """Summarize a text block with safety controls."""

    def compare_contradictions(self, fact_set_a: str, fact_set_b: str, **kwargs: Any) -> str:
        """Compare two fact sets and report contradictions."""
