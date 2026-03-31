"""Mockable extraction adapter that wraps LLM structured extraction calls."""

from __future__ import annotations

import logging
import re
from datetime import datetime

from app.models.schemas import DocumentChunk, LLMExtractedMatter
from app.services.interfaces import LLMServiceProtocol

LOGGER = logging.getLogger(__name__)


class LLMExtractionAdapter:
    """Adapter for extraction prompts with deterministic fallback behavior."""

    def __init__(self, llm: LLMServiceProtocol) -> None:
        self.llm = llm

    def extract_initial_fields(
        self,
        chunks: list[DocumentChunk],
        *,
        case_type_hint: str | None = None,
        jurisdiction_hint: str | None = None,
        language_hint: str | None = None,
    ) -> LLMExtractedMatter:
        """Extract initial canonical fields from chunked text."""
        if not chunks:
            return LLMExtractedMatter(
                case_type_candidate=case_type_hint,
                jurisdiction=jurisdiction_hint,
                language=language_hint or "English",
                notes=["No chunks available for extraction."],
                confidence=0.0,
            )

        evidence_text = "\n\n".join(
            f"[chunk:{chunk.id} file:{chunk.file_name}] {chunk.text[:1200]}"
            for chunk in chunks[:30]
        )
        system_prompt = (
            "You are a legal extraction engine. Extract only evidence-grounded fields. "
            "Do not invent names, dates, sections, or identifiers."
        )
        user_prompt = (
            "Extract candidate values for client name, case/court type, jurisdiction, "
            "incident dates, reliefs requested, legal section candidates, opposing parties, "
            "police references, and chronology points from the evidence.\n\n"
            f"Evidence:\n{evidence_text}"
        )

        try:
            structured = self.llm.generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_model=LLMExtractedMatter,
                temperature=0,
            )
            if isinstance(structured, LLMExtractedMatter):
                parsed = structured
            else:
                parsed = LLMExtractedMatter.model_validate(structured.model_dump())
            return self._apply_hints(
                parsed,
                case_type_hint=case_type_hint,
                jurisdiction_hint=jurisdiction_hint,
                language_hint=language_hint,
            )
        except Exception as exc:
            LOGGER.warning("Structured LLM extraction unavailable; using heuristic fallback. Reason: %s", exc)
            return self._heuristic_extract(
                chunks=chunks,
                case_type_hint=case_type_hint,
                jurisdiction_hint=jurisdiction_hint,
                language_hint=language_hint,
            )

    def _heuristic_extract(
        self,
        chunks: list[DocumentChunk],
        *,
        case_type_hint: str | None,
        jurisdiction_hint: str | None,
        language_hint: str | None,
    ) -> LLMExtractedMatter:
        """Deterministic extraction fallback to keep pipeline operational."""
        corpus = "\n".join(chunk.text for chunk in chunks[:40])

        client_name = self._extract_client_name(corpus)
        incident_dates = self._extract_dates(corpus)
        case_type = case_type_hint or self._extract_case_type(corpus)
        court_type = self._extract_court_type(corpus)
        reliefs = self._extract_reliefs(corpus)
        parties = self._extract_parties(corpus)
        legal_sections = self._extract_sections(corpus)
        police_refs = self._extract_police_refs(corpus)

        return LLMExtractedMatter(
            client_name=client_name,
            case_type_candidate=case_type,
            court_type_candidate=court_type,
            jurisdiction=jurisdiction_hint,
            language=language_hint or "English",
            opposing_parties=parties,
            incident_dates=incident_dates,
            reliefs_requested=reliefs,
            legal_sections_candidate=legal_sections,
            chronology_points=[
                f"Incident/record date identified: {date_value}"
                for date_value in incident_dates[:6]
            ],
            police_references=police_refs,
            confidence=0.55,
            notes=["Heuristic extraction fallback used."],
        )

    @staticmethod
    def _apply_hints(
        result: LLMExtractedMatter,
        *,
        case_type_hint: str | None,
        jurisdiction_hint: str | None,
        language_hint: str | None,
    ) -> LLMExtractedMatter:
        """Apply API hints as authoritative overrides when provided."""
        if case_type_hint:
            result.case_type_candidate = case_type_hint
        if jurisdiction_hint:
            result.jurisdiction = jurisdiction_hint
        if language_hint:
            result.language = language_hint
        return result

    @staticmethod
    def _extract_client_name(corpus: str) -> str | None:
        patterns = [
            r"(?:Client Name|Petitioner|Complainant)\s*[:\-]\s*([A-Za-z][A-Za-z\s\.'-]{2,80})",
            r"(?:I,\s*)([A-Za-z][A-Za-z\s\.'-]{2,80})(?:,\s*aged|\s*resident)",
        ]
        for pattern in patterns:
            match = re.search(pattern, corpus, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        return None

    @staticmethod
    def _extract_dates(corpus: str) -> list[str]:
        raw_dates = re.findall(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", corpus)
        normalized: list[str] = []
        for raw_date in raw_dates:
            parsed = None
            for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%m/%d/%Y", "%m-%d-%Y"):
                try:
                    parsed = datetime.strptime(raw_date, fmt).date().isoformat()
                    break
                except ValueError:
                    continue
            if parsed and parsed not in normalized:
                normalized.append(parsed)
        return normalized[:12]

    @staticmethod
    def _extract_case_type(corpus: str) -> str | None:
        match = re.search(
            r"(?:Case Type|Nature of Case)\s*[:\-]\s*([A-Za-z][A-Za-z\s/_-]{2,80})",
            corpus,
            re.IGNORECASE,
        )
        return " ".join(match.group(1).split()).strip() if match else None

    @staticmethod
    def _extract_court_type(corpus: str) -> str | None:
        match = re.search(
            r"(?:Court|Court Type)\s*[:\-]\s*([A-Za-z][A-Za-z\s/_-]{2,80})",
            corpus,
            re.IGNORECASE,
        )
        return " ".join(match.group(1).split()).strip() if match else None

    @staticmethod
    def _extract_reliefs(corpus: str) -> list[str]:
        relief_lines = re.findall(
            r"(?:prayer|relief sought|it is prayed)\s*[:\-]\s*(.{10,220})",
            corpus,
            re.IGNORECASE,
        )
        return [line.strip() for line in relief_lines[:5]]

    @staticmethod
    def _extract_parties(corpus: str) -> list[str]:
        matches = re.findall(
            r"(?:Respondent|Opposite Party|Accused)\s*[:\-]\s*([A-Za-z][A-Za-z\s\.'-]{2,80})",
            corpus,
            re.IGNORECASE,
        )
        unique: list[str] = []
        for name in matches:
            normalized = name.strip()
            if normalized not in unique:
                unique.append(normalized)
        return unique[:10]

    @staticmethod
    def _extract_sections(corpus: str) -> list[str]:
        matches = re.findall(r"\b(?:Section|Sec\.?)\s*\d+[A-Za-z]?\b", corpus, re.IGNORECASE)
        unique: list[str] = []
        for section in matches:
            normalized = section.strip()
            if normalized not in unique:
                unique.append(normalized)
        return unique[:12]

    @staticmethod
    def _extract_police_refs(corpus: str) -> list[str]:
        matches = re.findall(
            r"\b(?:FIR|Diary|Complaint)\s*(?:No\.?|Number)?\s*[:\-]?\s*([A-Za-z0-9/-]{2,30})",
            corpus,
            re.IGNORECASE,
        )
        unique: list[str] = []
        for ref in matches:
            normalized = ref.strip()
            if normalized not in unique:
                unique.append(normalized)
        return unique[:10]
