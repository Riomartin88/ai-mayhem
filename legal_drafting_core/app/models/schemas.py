"""Pydantic schemas for API contracts and internal service data exchange."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class MissingSeverity(str, Enum):
    """Severity levels for missing information prompts."""

    CRITICAL = "critical"
    IMPORTANT = "important"
    OPTIONAL = "optional"


class ValidationSeverity(str, Enum):
    """Severity levels for validation findings."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class AssertionStatus(str, Enum):
    """Support status for factual assertions."""

    SUPPORTED = "supported"
    WEAK = "weak"
    MISSING = "missing"
    CONTRADICTED = "contradicted"


class ReviewStatus(str, Enum):
    """Human-review status for a matter brief."""

    NEEDS_REVIEW = "needs_review"
    READY_FOR_DRAFT = "ready_for_draft"
    DRAFT_GENERATED = "draft_generated"


class DocumentType(str, Enum):
    """Supported controlled drafting document types."""

    GENERIC_PETITION = "generic_petition"
    COMPLAINT = "complaint"
    AFFIDAVIT = "affidavit"
    LEGAL_NOTICE = "legal_notice"


class UploadedFileRecord(BaseModel):
    """Metadata record for an uploaded source document."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    original_name: str
    stored_name: str
    stored_path: str
    mime_type: str
    size_bytes: int
    sha256: str
    is_duplicate: bool = False
    duplicate_of_file_id: str | None = None
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)
    page_count: int | None = None
    extracted_text_chars: int = 0
    chunk_count: int = 0
    parser_used: str | None = None
    ocr_attempted: bool = False
    ocr_succeeded: bool = False
    warnings: list[str] = Field(default_factory=list)


class DocumentChunk(BaseModel):
    """Text chunk created from a source file for retrieval and citation."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    file_id: str
    file_name: str
    page_number: int | None = None
    chunk_index: int
    text: str
    start_char: int | None = None
    end_char: int | None = None
    token_estimate: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ParsedPage(BaseModel):
    """Parsed page-level text payload for citation-preserving chunking."""

    page_number: int | None = None
    text: str = ""


class ParsedDocument(BaseModel):
    """Result model produced by parser abstraction."""

    parser_name: str
    text: str = ""
    pages: list[ParsedPage] = Field(default_factory=list)
    ocr_attempted: bool = False
    ocr_succeeded: bool = False
    warnings: list[str] = Field(default_factory=list)


class EvidenceRef(BaseModel):
    """Evidence pointer to support extracted fields and assertions."""

    file_id: str
    file_name: str
    page_number: int | None = None
    chunk_id: str | None = None
    snippet: str | None = None
    char_start: int | None = None
    char_end: int | None = None


class ExtractedField(BaseModel):
    """Canonical extracted field with confidence and evidentiary support."""

    value: Any = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    notes: str | None = None


class Party(BaseModel):
    """Party details in the legal matter."""

    name: str
    role: str
    address: str | None = None
    identifier: str | None = None
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class PropertyDetail(BaseModel):
    """Property metadata commonly seen in civil/property matters."""

    property_id: str = Field(default_factory=lambda: str(uuid4()))
    description: str | None = None
    address: str | None = None
    survey_number: str | None = None
    title_reference: str | None = None
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class EventChronologyItem(BaseModel):
    """Chronology event with date and evidence."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    event_date: str | None = None
    description: str
    location: str | None = None
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class PoliceReference(BaseModel):
    """Police complaint/FIR linkage with source evidence."""

    station_name: str | None = None
    complaint_number: str | None = None
    diary_number: str | None = None
    fir_number: str | None = None
    reference_date: str | None = None
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class ProceedingReference(BaseModel):
    """Prior proceeding reference extracted from previous orders/petitions."""

    case_number: str | None = None
    court_name: str | None = None
    order_date: str | None = None
    summary: str | None = None
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class MissingInfoItem(BaseModel):
    """Missing information item that should trigger targeted follow-up."""

    key: str
    question: str
    reason: str
    severity: MissingSeverity = MissingSeverity.IMPORTANT
    related_fields: list[str] = Field(default_factory=list)


class ContradictionItem(BaseModel):
    """Contradiction entry with optional two-sided evidence references."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    description: str
    field_paths: list[str] = Field(default_factory=list)
    severity: ValidationSeverity = ValidationSeverity.WARNING
    evidence_side_a: list[EvidenceRef] = Field(default_factory=list)
    evidence_side_b: list[EvidenceRef] = Field(default_factory=list)
    resolution_needed: str | None = None


class FactualAssertion(BaseModel):
    """Normalized factual statement used in drafting and validation."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    text: str
    category: str
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    status: AssertionStatus = AssertionStatus.WEAK


class ValidationIssue(BaseModel):
    """Validation result item for rule/LLM checks."""

    code: str
    message: str
    severity: ValidationSeverity
    field_path: str | None = None
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    recommendation: str | None = None


class ValidationReport(BaseModel):
    """Aggregate validation report with quality scores."""

    issues: list[ValidationIssue] = Field(default_factory=list)
    unresolved_placeholders: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    evidence_coverage_score: float = Field(default=0.0, ge=0.0, le=100.0)
    draft_completeness_score: float = Field(default=0.0, ge=0.0, le=100.0)
    template_compliance_score: float = Field(default=0.0, ge=0.0, le=100.0)


class MatterBrief(BaseModel):
    """Canonical matter schema used for drafting workflow."""

    matter_id: str = Field(default_factory=lambda: str(uuid4()))
    case_type_candidate: ExtractedField = Field(default_factory=ExtractedField)
    court_type_candidate: ExtractedField = Field(default_factory=ExtractedField)
    jurisdiction: ExtractedField = Field(default_factory=ExtractedField)
    language: ExtractedField = Field(default_factory=ExtractedField)
    client_name: ExtractedField = Field(default_factory=ExtractedField)
    opposing_parties: list[Party] = Field(default_factory=list)
    advocates: list[Party] = Field(default_factory=list)
    incident_dates: list[ExtractedField] = Field(default_factory=list)
    property_details: list[PropertyDetail] = Field(default_factory=list)
    chronology: list[EventChronologyItem] = Field(default_factory=list)
    prior_complaints: list[PoliceReference] = Field(default_factory=list)
    police_references: list[PoliceReference] = Field(default_factory=list)
    prior_proceedings: list[ProceedingReference] = Field(default_factory=list)
    causes_of_action: list[ExtractedField] = Field(default_factory=list)
    legal_sections_candidate: list[ExtractedField] = Field(default_factory=list)
    reliefs_requested: list[ExtractedField] = Field(default_factory=list)
    supporting_documents: list[str] = Field(default_factory=list)
    missing_information: list[MissingInfoItem] = Field(default_factory=list)
    contradictions: list[ContradictionItem] = Field(default_factory=list)
    factual_assertions: list[FactualAssertion] = Field(default_factory=list)
    source_documents: list[UploadedFileRecord] = Field(default_factory=list)
    review_status: ReviewStatus = ReviewStatus.NEEDS_REVIEW
    followup_answers: dict[str, str] = Field(default_factory=dict)


class FollowUpQuestion(BaseModel):
    """Question generated from missing fields or contradictions."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    key: str
    question: str
    priority: MissingSeverity
    reason: str
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class DraftSection(BaseModel):
    """Structured section of a generated legal draft."""

    heading: str
    content: str
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class DraftRequest(BaseModel):
    """Draft generation request payload."""

    document_type: DocumentType
    template_name: str | None = None
    drafting_preferences: dict[str, str] = Field(default_factory=dict)
    include_internal_citations: bool = True


class DraftOutput(BaseModel):
    """Generated draft payload plus validation-related metadata."""

    draft_id: str = Field(default_factory=lambda: str(uuid4()))
    matter_id: str
    document_type: DocumentType
    template_used: str
    raw_text: str
    sections: list[DraftSection] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    placeholders: list[str] = Field(default_factory=list)
    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    validation_report: ValidationReport | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ExportArtifact(BaseModel):
    """Representation of an exported artifact."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    matter_id: str
    format: str
    content: str | None = None
    file_path: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UploadSummaryResponse(BaseModel):
    """Response returned by the upload endpoint."""

    uploaded_files: list[UploadedFileRecord] = Field(default_factory=list)
    total_files: int = 0
    duplicate_files: int = 0
    warnings: list[str] = Field(default_factory=list)


class CreateMatterRequest(BaseModel):
    """Request payload to create an initial matter brief from uploads."""

    file_ids: list[str]
    case_type_hint: str | None = None
    jurisdiction_hint: str | None = None
    language_hint: str | None = None


class CreateMatterResponse(BaseModel):
    """Response payload for matter creation."""

    matter_id: str
    summary: MatterBrief


class FollowUpQuestionsResponse(BaseModel):
    """Response payload containing follow-up questions."""

    matter_id: str
    questions: list[FollowUpQuestion] = Field(default_factory=list)


class FollowUpAnswersRequest(BaseModel):
    """Request payload to apply user follow-up answers."""

    answers: dict[str, str] = Field(default_factory=dict)


class LLMExtractedMatter(BaseModel):
    """Structured extraction result produced by the LLM extraction adapter."""

    client_name: str | None = None
    case_type_candidate: str | None = None
    court_type_candidate: str | None = None
    jurisdiction: str | None = None
    language: str | None = None
    opposing_parties: list[str] = Field(default_factory=list)
    incident_dates: list[str] = Field(default_factory=list)
    reliefs_requested: list[str] = Field(default_factory=list)
    causes_of_action: list[str] = Field(default_factory=list)
    legal_sections_candidate: list[str] = Field(default_factory=list)
    chronology_points: list[str] = Field(default_factory=list)
    police_references: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)
