"""Matter extraction service with evidence-grounded LLM + rule pipeline."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException

from app.config import Settings
from app.models.schemas import (
    AssertionStatus,
    ContradictionItem,
    CreateMatterRequest,
    EventChronologyItem,
    EvidenceRef,
    ExtractedField,
    FactualAssertion,
    MatterBrief,
    MissingInfoItem,
    MissingSeverity,
    Party,
    PoliceReference,
    ReviewStatus,
    ValidationSeverity,
)
from app.services.interfaces import (
    ContradictionServiceProtocol,
    ExtractionServiceProtocol,
    LLMExtractionAdapterProtocol,
)
from app.services.store import InMemoryStore

LOGGER = logging.getLogger(__name__)


class ExtractionService(ExtractionServiceProtocol):
    """Builds and updates a structured matter brief from uploaded evidence."""

    def __init__(
        self,
        settings: Settings,
        store: InMemoryStore,
        extraction_adapter: LLMExtractionAdapterProtocol,
        contradiction_service: ContradictionServiceProtocol,
    ) -> None:
        self.settings = settings
        self.store = store
        self.extraction_adapter = extraction_adapter
        self.contradiction_service = contradiction_service

    def create_matter_from_uploads(self, request: CreateMatterRequest) -> MatterBrief:
        """Create a matter brief from uploaded records with evidence-linked fields."""
        if not request.file_ids:
            raise HTTPException(status_code=400, detail="file_ids cannot be empty.")

        source_files = []
        all_chunks = []
        for file_id in request.file_ids:
            file_record = self.store.get_file(file_id)
            if file_record is None:
                raise HTTPException(status_code=404, detail=f"Uploaded file not found: {file_id}")
            source_files.append(file_record)
            all_chunks.extend(self.store.get_chunks_for_file(file_id))

        llm_result = self.extraction_adapter.extract_initial_fields(
            all_chunks,
            case_type_hint=request.case_type_hint,
            jurisdiction_hint=request.jurisdiction_hint,
            language_hint=request.language_hint,
        )

        rule_dates = self._extract_dates([chunk.text for chunk in all_chunks])
        incident_dates = self._merge_unique(rule_dates, llm_result.incident_dates)
        client_name_value = llm_result.client_name or self._extract_client_name([chunk.text for chunk in all_chunks])

        client_name_field = self._build_field(
            value=client_name_value or "[TBD - confirm client name]",
            chunks=all_chunks,
            confidence=0.85 if client_name_value else 0.0,
            notes="LLM/rule merged extraction",
            unresolved_placeholder="[TBD - confirm client name]",
        )
        case_type_field = self._build_field(
            value=llm_result.case_type_candidate or request.case_type_hint or "[TBD - confirm case type]",
            chunks=all_chunks,
            confidence=self._confidence_for_candidate(
                value=llm_result.case_type_candidate,
                hint=request.case_type_hint,
                base=llm_result.confidence,
            ),
            unresolved_placeholder="[TBD - confirm case type]",
            allow_without_evidence=bool(request.case_type_hint),
        )
        court_type_field = self._build_field(
            value=llm_result.court_type_candidate or "[TBD - confirm court type]",
            chunks=all_chunks,
            confidence=0.65 if llm_result.court_type_candidate else 0.1,
            unresolved_placeholder="[TBD - confirm court type]",
        )
        jurisdiction_field = self._build_field(
            value=llm_result.jurisdiction or request.jurisdiction_hint or "[TBD - confirm jurisdiction]",
            chunks=all_chunks,
            confidence=self._confidence_for_candidate(
                value=llm_result.jurisdiction,
                hint=request.jurisdiction_hint,
                base=llm_result.confidence,
            ),
            unresolved_placeholder="[TBD - confirm jurisdiction]",
            allow_without_evidence=bool(request.jurisdiction_hint),
        )
        language_field = self._build_field(
            value=llm_result.language or request.language_hint or "English",
            chunks=all_chunks,
            confidence=0.8 if llm_result.language or request.language_hint else 0.4,
            unresolved_placeholder="[TBD - confirm language]",
            allow_without_evidence=True,
        )

        incident_fields = [
            self._build_field(
                value=date_value,
                chunks=all_chunks,
                confidence=0.7,
                unresolved_placeholder="[TBD - confirm exact date]",
            )
            for date_value in incident_dates
        ]
        chronology = self._build_chronology(
            incident_dates=incident_dates,
            chronology_points=llm_result.chronology_points,
            chunks=all_chunks,
        )
        opposing_parties = self._build_parties(llm_result.opposing_parties, all_chunks)
        police_references = self._build_police_refs(llm_result.police_references, all_chunks)
        legal_sections = [
            self._build_field(
                value=section,
                chunks=all_chunks,
                confidence=0.62,
                unresolved_placeholder="[TBD - confirm legal section(s)]",
            )
            for section in llm_result.legal_sections_candidate
        ]
        causes = [
            self._build_field(
                value=cause,
                chunks=all_chunks,
                confidence=0.58,
                unresolved_placeholder="[TBD - confirm cause of action]",
            )
            for cause in llm_result.causes_of_action
        ]
        reliefs = [
            self._build_field(
                value=relief,
                chunks=all_chunks,
                confidence=0.72,
                unresolved_placeholder="[TBD - confirm relief sought]",
                allow_without_evidence=True,
            )
            for relief in llm_result.reliefs_requested
        ]

        base_contradictions = self._detect_client_name_contradictions(all_chunks, client_name_value)
        assertions = self._build_assertions(all_chunks)
        missing_info = self._build_missing_info(
            client_name=client_name_value,
            incident_dates=incident_dates,
            reliefs_requested=llm_result.reliefs_requested,
        )

        matter = MatterBrief(
            matter_id=str(uuid4()),
            case_type_candidate=case_type_field,
            court_type_candidate=court_type_field,
            jurisdiction=jurisdiction_field,
            language=language_field,
            client_name=client_name_field,
            opposing_parties=opposing_parties,
            incident_dates=incident_fields,
            chronology=chronology,
            prior_complaints=police_references,
            police_references=police_references,
            causes_of_action=causes,
            legal_sections_candidate=legal_sections,
            reliefs_requested=reliefs,
            supporting_documents=[doc.original_name for doc in source_files],
            missing_information=missing_info,
            contradictions=base_contradictions,
            factual_assertions=assertions,
            source_documents=source_files,
            review_status=ReviewStatus.NEEDS_REVIEW,
        )
        matter.contradictions = self.contradiction_service.detect(matter)

        self.store.save_matter(matter)
        LOGGER.info(
            "Created matter %s from %d source files and %d chunks",
            matter.matter_id,
            len(source_files),
            len(all_chunks),
        )
        return matter

    def get_matter(self, matter_id: str) -> MatterBrief:
        """Fetch matter by id."""
        matter = self.store.get_matter(matter_id)
        if matter is None:
            raise HTTPException(status_code=404, detail=f"Matter not found: {matter_id}")
        return matter

    def merge_followup_answers(self, matter_id: str, answers: dict[str, str]) -> MatterBrief:
        """Merge user follow-up answers into matter brief and update review status."""
        matter = self.get_matter(matter_id)
        matter.followup_answers.update(answers)

        if answers.get("client_name"):
            matter.client_name = ExtractedField(value=answers["client_name"], confidence=0.95)
        if answers.get("reliefs_requested"):
            matter.reliefs_requested.append(
                ExtractedField(
                    value=answers["reliefs_requested"],
                    confidence=0.93,
                    notes="User-provided follow-up answer",
                )
            )
        if answers.get("incident_dates"):
            incident_dates = self._extract_dates([answers["incident_dates"]])
            for incident_date in incident_dates:
                matter.incident_dates.append(ExtractedField(value=incident_date, confidence=0.9))

        answered_keys = set(answers.keys())
        matter.missing_information = [
            item for item in matter.missing_information if item.key not in answered_keys
        ]

        matter.contradictions = self.contradiction_service.detect(matter)

        if not matter.missing_information and not matter.contradictions:
            matter.review_status = ReviewStatus.READY_FOR_DRAFT
        else:
            matter.review_status = ReviewStatus.NEEDS_REVIEW

        self.store.save_matter(matter)
        LOGGER.info("Merged %d follow-up answers for matter %s", len(answers), matter_id)
        return matter

    def _build_field(
        self,
        value: str,
        chunks: list,
        confidence: float,
        notes: str | None = None,
        unresolved_placeholder: str | None = None,
        allow_without_evidence: bool = False,
    ) -> ExtractedField:
        """Build extracted field with evidence refs resolved from chunk text."""
        evidence = self._find_evidence_refs(value=value, chunks=chunks)
        normalized_value = value
        resolved_notes = notes
        resolved_confidence = max(0.0, min(confidence, 1.0))

        if (
            not allow_without_evidence
            and normalized_value
            and not normalized_value.startswith("[TBD")
            and not evidence
        ):
            normalized_value = unresolved_placeholder or "[TBD - unresolved; evidence not found]"
            resolved_confidence = 0.0
            unresolved_note = "Unresolved because extracted value lacked supporting evidence."
            resolved_notes = f"{notes} {unresolved_note}".strip() if notes else unresolved_note

        return ExtractedField(
            value=normalized_value,
            confidence=resolved_confidence,
            evidence_refs=evidence,
            notes=resolved_notes,
        )

    def _build_parties(self, party_names: list[str], chunks: list) -> list[Party]:
        """Build party objects from extracted party name candidates."""
        parties: list[Party] = []
        for name in party_names:
            parties.append(
                Party(
                    name=name,
                    role="respondent",
                    evidence_refs=self._find_evidence_refs(name, chunks),
                )
            )
        return parties

    def _build_police_refs(self, refs: list[str], chunks: list) -> list[PoliceReference]:
        """Build police reference records from extracted reference strings."""
        police_records: list[PoliceReference] = []
        for ref in refs:
            normalized = ref.strip()
            if not normalized:
                continue
            police_records.append(
                PoliceReference(
                    complaint_number=normalized,
                    evidence_refs=self._find_evidence_refs(normalized, chunks),
                )
            )
        return police_records

    def _build_chronology(
        self,
        incident_dates: list[str],
        chronology_points: list[str],
        chunks: list,
    ) -> list[EventChronologyItem]:
        """Build chronology from merged date and point extraction signals."""
        chronology: list[EventChronologyItem] = []

        for date_value in incident_dates[:8]:
            chronology.append(
                EventChronologyItem(
                    event_date=date_value,
                    description=f"Event identified from source documents on {date_value}.",
                    evidence_refs=self._find_evidence_refs(date_value, chunks),
                )
            )

        for point in chronology_points[:10]:
            chronology.append(
                EventChronologyItem(
                    event_date=None,
                    description=point,
                    evidence_refs=self._find_evidence_refs(point, chunks),
                )
            )
        return chronology

    def _build_assertions(self, chunks: list) -> list[FactualAssertion]:
        """Create initial assertion set from top chunks with evidence references."""
        assertions: list[FactualAssertion] = []
        for chunk in chunks[:20]:
            snippet = (chunk.text or "").strip()
            if not snippet:
                continue
            snippet = snippet[:300]
            assertion_evidence = [
                EvidenceRef(
                    file_id=chunk.file_id,
                    file_name=chunk.file_name,
                    page_number=chunk.page_number,
                    chunk_id=chunk.id,
                    snippet=snippet,
                    char_start=chunk.start_char,
                    char_end=chunk.end_char,
                )
            ]
            assertions.append(
                FactualAssertion(
                    text=snippet,
                    category="source_statement",
                    evidence_refs=assertion_evidence,
                    confidence=0.66,
                    status=AssertionStatus.SUPPORTED,
                )
            )
        return assertions

    def _build_missing_info(
        self,
        client_name: str | None,
        incident_dates: list[str],
        reliefs_requested: list[str],
    ) -> list[MissingInfoItem]:
        """Build missing information checklist from extraction quality."""
        missing: list[MissingInfoItem] = []
        if not client_name:
            missing.append(
                MissingInfoItem(
                    key="client_name",
                    question="Please confirm the full legal name of the client/petitioner.",
                    reason="Client identity is mandatory in cause title and verification.",
                    severity=MissingSeverity.CRITICAL,
                    related_fields=["client_name"],
                )
            )
        if not incident_dates:
            missing.append(
                MissingInfoItem(
                    key="incident_dates",
                    question="Please provide verified incident date(s) in DD/MM/YYYY format.",
                    reason="Chronology cannot be finalized without incident date(s).",
                    severity=MissingSeverity.IMPORTANT,
                    related_fields=["incident_dates", "chronology"],
                )
            )
        if not reliefs_requested:
            missing.append(
                MissingInfoItem(
                    key="reliefs_requested",
                    question="Please specify the exact relief(s) sought from the court.",
                    reason="Relief clause is required for draft prayer section.",
                    severity=MissingSeverity.IMPORTANT,
                    related_fields=["reliefs_requested"],
                )
            )
        return missing

    def _find_evidence_refs(self, value: str, chunks: list, max_refs: int = 3) -> list[EvidenceRef]:
        """Find best-matching evidence references for an extracted value."""
        value = value.strip()
        if not value or value.startswith("[TBD"):
            return []

        value_terms = set(re.findall(r"[a-zA-Z0-9]{2,}", value.lower()))
        if not value_terms:
            return []

        scored_chunks: list[tuple[int, int, object]] = []
        for chunk in chunks:
            chunk_text = (chunk.text or "").lower()
            chunk_terms = set(re.findall(r"[a-zA-Z0-9]{2,}", chunk_text))
            overlap = len(value_terms.intersection(chunk_terms))
            if overlap <= 0 and value.lower() not in chunk_text:
                continue
            score = overlap + (3 if value.lower() in chunk_text else 0)
            scored_chunks.append((score, chunk.chunk_index, chunk))

        scored_chunks.sort(key=lambda item: (item[0], -item[1]), reverse=True)
        evidence_refs: list[EvidenceRef] = []
        for _, _, chunk in scored_chunks[:max_refs]:
            char_start = None
            char_end = None
            text_lower = (chunk.text or "").lower()
            idx = text_lower.find(value.lower())
            if idx >= 0:
                char_start = (chunk.start_char or 0) + idx
                char_end = char_start + len(value)
            evidence_refs.append(
                EvidenceRef(
                    file_id=chunk.file_id,
                    file_name=chunk.file_name,
                    page_number=chunk.page_number,
                    chunk_id=chunk.id,
                    snippet=(chunk.text or "")[:240],
                    char_start=char_start,
                    char_end=char_end,
                )
            )
        return evidence_refs

    def _detect_client_name_contradictions(
        self,
        chunks: list,
        chosen_name: str | None,
    ) -> list[ContradictionItem]:
        """Detect contradictory client-name candidates across evidence chunks."""
        candidates = self._extract_candidate_client_names(chunks)
        unique = list(dict.fromkeys(candidates))
        if len(unique) <= 1:
            return []

        canonical = (chosen_name or unique[0]).strip().lower()
        conflicting = [name for name in unique if name.strip().lower() != canonical]
        if not conflicting:
            return []

        primary_name = chosen_name or unique[0]
        secondary_name = conflicting[0]
        return [
            ContradictionItem(
                description=(
                    f"Multiple client name variants found: '{primary_name}' and '{secondary_name}'."
                ),
                field_paths=["client_name"],
                severity=ValidationSeverity.WARNING,
                evidence_side_a=self._find_evidence_refs(primary_name, chunks),
                evidence_side_b=self._find_evidence_refs(secondary_name, chunks),
                resolution_needed="Confirm one canonical client name for final draft.",
            )
        ]

    @staticmethod
    def _extract_candidate_client_names(chunks: list) -> list[str]:
        """Extract potential client-name strings from chunks."""
        pattern = re.compile(
            r"(?:Client Name|Petitioner|Complainant)\s*[:\-]\s*([A-Za-z][A-Za-z\s\.'-]{2,80})",
            re.IGNORECASE,
        )
        candidates: list[str] = []
        for chunk in chunks:
            for match in pattern.findall(chunk.text or ""):
                value = " ".join(match.split()).strip()
                if value:
                    candidates.append(value)
        return candidates

    @staticmethod
    def _extract_client_name(all_chunks_text: list[str]) -> str | None:
        """Heuristic fallback for extracting client name from chunk text."""
        patterns = [
            r"(?:Client Name|Petitioner|Complainant)\s*[:\-]\s*([A-Za-z][A-Za-z\s\.'-]{2,80})",
            r"(?:I,\s*)([A-Za-z][A-Za-z\s\.'-]{2,80})(?:,\s*aged|\s*resident)",
        ]
        corpus = "\n".join(all_chunks_text)
        for pattern in patterns:
            match = re.search(pattern, corpus, re.IGNORECASE)
            if match:
                return " ".join(match.group(1).split()).strip()
        return None

    @staticmethod
    def _extract_dates(all_chunks_text: list[str]) -> list[str]:
        """Extract and normalize date-like signals from text."""
        corpus = "\n".join(all_chunks_text)
        raw_dates = re.findall(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", corpus)
        normalized: list[str] = []
        for raw in raw_dates:
            normalized_date = ExtractionService._normalize_date(raw)
            if normalized_date and normalized_date not in normalized:
                normalized.append(normalized_date)
        return normalized[:16]

    @staticmethod
    def _normalize_date(raw_date: str) -> str | None:
        """Normalize common date formats to ISO strings."""
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%m/%d/%Y", "%m-%d-%Y"):
            try:
                return datetime.strptime(raw_date, fmt).date().isoformat()
            except ValueError:
                continue
        return None

    @staticmethod
    def _merge_unique(primary: list[str], secondary: list[str]) -> list[str]:
        """Merge two string lists preserving original order and uniqueness."""
        merged: list[str] = []
        for value in [*primary, *secondary]:
            normalized = value.strip()
            if normalized and normalized not in merged:
                merged.append(normalized)
        return merged

    @staticmethod
    def _confidence_for_candidate(value: str | None, hint: str | None, base: float) -> float:
        """Compute extraction confidence from hint and model signals."""
        if hint:
            return 0.95
        if value:
            return max(0.55, min(base, 0.85))
        return 0.1
