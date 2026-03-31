"""Controlled template-based drafting service with evidence-grounded safeguards."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from fastapi import HTTPException
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.config import Settings
from app.models.schemas import AssertionStatus, DraftOutput, DraftRequest, DraftSection, MatterBrief
from app.services.interfaces import DraftingServiceProtocol
from app.services.store import InMemoryStore


class DraftingService(DraftingServiceProtocol):
    """Render legal drafts through strict templates and controlled placeholders."""

    TEMPLATE_MAP = {
        "generic_petition": "generic_petition.j2",
        "complaint": "complaint.j2",
        "affidavit": "affidavit.j2",
        "legal_notice": "legal_notice.j2",
    }

    def __init__(self, settings: Settings, store: InMemoryStore) -> None:
        self.settings = settings
        self.store = store
        self.jinja_env = Environment(
            loader=FileSystemLoader(str(settings.templates_path)),
            autoescape=False,
            trim_blocks=True,
            lstrip_blocks=True,
            undefined=StrictUndefined,
        )

    def generate_draft(self, matter: MatterBrief, request: DraftRequest) -> DraftOutput:
        """Generate a draft using only supported facts and explicit placeholders."""
        template_name = request.template_name or self._resolve_template_name(request.document_type.value)
        template = self._load_template(template_name)

        context = self._build_context(matter=matter, request=request)
        rendered = template.render(**context).strip()

        placeholders = re.findall(r"\[TBD[^\]]*\]", rendered)
        unsupported_claims = self._collect_unsupported_claims(matter)
        unsupported_in_draft = [
            claim for claim in unsupported_claims if self._contains_claim(rendered, claim)
        ]

        sections = self._build_sections(rendered=rendered, headings=context["section_headings"])
        draft = DraftOutput(
            matter_id=matter.matter_id,
            document_type=request.document_type,
            template_used=template_name,
            raw_text=rendered,
            sections=sections,
            placeholders=placeholders,
            unsupported_claims=unsupported_in_draft,
        )
        self.store.save_draft(draft)
        return draft

    def _load_template(self, template_name: str):
        """Load Jinja template and raise user-facing error if missing."""
        try:
            return self.jinja_env.get_template(template_name)
        except Exception as exc:  # pragma: no cover - defensive path
            raise HTTPException(status_code=400, detail=f"Template not found: {template_name}") from exc

    @classmethod
    def _resolve_template_name(cls, document_type: str) -> str:
        """Resolve template by requested document type."""
        return cls.TEMPLATE_MAP.get(document_type, "generic_petition.j2")

    def _build_context(self, matter: MatterBrief, request: DraftRequest) -> dict[str, Any]:
        """Build draft context with explicit placeholders for unresolved facts."""
        client_name = self._resolved_or_placeholder(
            value=str(matter.client_name.value or "").strip(),
            placeholder="[TBD - confirm client name]",
        )
        court_name = self._resolved_or_placeholder(
            value=str(matter.court_type_candidate.value or "").strip(),
            placeholder="[TBD - confirm court type]",
        )
        jurisdiction = self._resolved_or_placeholder(
            value=str(matter.jurisdiction.value or "").strip(),
            placeholder="[TBD - confirm jurisdiction]",
        )
        case_type = self._resolved_or_placeholder(
            value=str(matter.case_type_candidate.value or "").strip(),
            placeholder="[TBD - confirm case type]",
        )

        respondents = [party.name for party in matter.opposing_parties if party.name]
        if not respondents:
            respondents = ["[TBD - confirm respondent/opposite party details]"]

        chronology_lines = self._build_chronology_lines(
            matter=matter,
            include_internal_citations=request.include_internal_citations,
        )
        if not chronology_lines:
            chronology_lines = [
                {
                    "date": "[TBD - confirm exact date]",
                    "description": "[TBD - confirm chronology item and source evidence]",
                }
            ]

        relief_lines = [
            str(field.value).strip()
            for field in matter.reliefs_requested
            if field.value and not str(field.value).startswith("[TBD")
        ]
        if not relief_lines:
            relief_lines = ["[TBD - confirm relief sought]"]

        legal_basis_lines = [
            str(field.value).strip()
            for field in matter.legal_sections_candidate
            if field.value and not str(field.value).startswith("[TBD")
        ]
        if not legal_basis_lines:
            legal_basis_lines = ["[TBD - confirm legal section(s)]"]

        factual_background = self._build_factual_background(matter, request.include_internal_citations)
        if not factual_background:
            factual_background = ["[TBD - confirm factual background from source records]"]

        return {
            "matter": matter,
            "document_type": request.document_type.value,
            "today": date.today().isoformat(),
            "client_name": client_name,
            "court_name": court_name,
            "jurisdiction": jurisdiction,
            "case_type": case_type,
            "respondents": respondents,
            "chronology_lines": chronology_lines,
            "relief_lines": relief_lines,
            "legal_basis_lines": legal_basis_lines,
            "factual_background": factual_background,
            "drafting_preferences": request.drafting_preferences,
            "section_headings": self._required_headings(request.document_type.value),
            "assistant_notice": (
                "Prepared by drafting assistant for advocate review only; "
                "not a legal decision or legal advice."
            ),
        }

    @staticmethod
    def _build_chronology_lines(
        matter: MatterBrief,
        include_internal_citations: bool,
    ) -> list[dict[str, str]]:
        """Build chronology lines using evidence-backed entries only."""
        lines: list[dict[str, str]] = []
        for item in matter.chronology:
            if not item.evidence_refs:
                continue
            date_value = item.event_date or "[TBD - confirm exact date]"
            description = item.description or "[TBD - confirm chronology event details]"
            if include_internal_citations and item.evidence_refs:
                citation = DraftingService._format_citation(item.evidence_refs[0])
                description = f"{description} {citation}".strip()
            lines.append({"date": date_value, "description": description})
        return lines

    @staticmethod
    def _build_factual_background(matter: MatterBrief, include_internal_citations: bool) -> list[str]:
        """Build factual narrative from supported assertions only."""
        background_lines: list[str] = []
        for assertion in matter.factual_assertions:
            if assertion.status != AssertionStatus.SUPPORTED:
                continue
            if not assertion.evidence_refs:
                continue
            sentence = assertion.text.strip()
            if not sentence:
                continue
            if include_internal_citations:
                citation = DraftingService._format_citation(assertion.evidence_refs[0])
                background_lines.append(f"{sentence} {citation}".strip())
            else:
                background_lines.append(sentence)
        return background_lines[:12]

    @staticmethod
    def _format_citation(evidence_ref) -> str:
        """Format compact internal citation marker for evidence grounding."""
        page = f" p.{evidence_ref.page_number}" if evidence_ref.page_number else ""
        return f"[Evidence: {evidence_ref.file_name}{page}]"

    @staticmethod
    def _required_headings(document_type: str) -> list[str]:
        """Required section headings used for section extraction and validation."""
        base = ["FACTUAL BACKGROUND", "PRAYER"]
        if document_type == "affidavit":
            return ["DEPONENT DETAILS", "STATEMENT", "VERIFICATION"]
        if document_type == "legal_notice":
            return ["NOTICE FACTS", "DEMAND", "NOTICE PERIOD"]
        if document_type == "complaint":
            return ["FACTS OF COMPLAINT", "CAUSE OF ACTION", "PRAYER"]
        return ["FACTUAL BACKGROUND", "GROUNDS", "PRAYER", "VERIFICATION"]

    @staticmethod
    def _build_sections(rendered: str, headings: list[str]) -> list[DraftSection]:
        """Split rendered text into structured sections using heading markers."""
        sections: list[DraftSection] = []
        upper_text = rendered.upper()
        positions: list[tuple[int, str]] = []
        for heading in headings:
            idx = upper_text.find(heading.upper())
            if idx >= 0:
                positions.append((idx, heading))

        positions.sort(key=lambda item: item[0])
        if not positions:
            return [DraftSection(heading="DRAFT", content=rendered)]

        for i, (start, heading) in enumerate(positions):
            end = positions[i + 1][0] if i + 1 < len(positions) else len(rendered)
            content = rendered[start:end].strip()
            sections.append(DraftSection(heading=heading, content=content))
        return sections

    @staticmethod
    def _collect_unsupported_claims(matter: MatterBrief) -> list[str]:
        """Collect unsupported assertions that must not appear in final draft."""
        claims: list[str] = []
        for assertion in matter.factual_assertions:
            if assertion.status in {
                AssertionStatus.MISSING,
                AssertionStatus.CONTRADICTED,
                AssertionStatus.WEAK,
            }:
                claims.append(assertion.text.strip())
        return [claim for claim in claims if claim]

    @staticmethod
    def _contains_claim(draft_text: str, claim: str) -> bool:
        """Check if unsupported claim appears in draft text."""
        normalized_draft = re.sub(r"\s+", " ", draft_text.lower())
        normalized_claim = re.sub(r"\s+", " ", claim.lower())
        if not normalized_claim:
            return False
        return normalized_claim[:180] in normalized_draft

    @staticmethod
    def _resolved_or_placeholder(value: str, placeholder: str) -> str:
        """Return value unless unresolved, otherwise explicit placeholder."""
        if not value or value.startswith("[TBD"):
            return placeholder
        return value
