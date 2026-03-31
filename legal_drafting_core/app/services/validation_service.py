"""Validation service for grounding, contradictions, and template compliance."""

from __future__ import annotations

import re

from app.models.schemas import (
    AssertionStatus,
    DraftOutput,
    MatterBrief,
    ValidationIssue,
    ValidationReport,
    ValidationSeverity,
)
from app.services.interfaces import ContradictionServiceProtocol, ValidationServiceProtocol


class ValidationService(ValidationServiceProtocol):
    """Run deterministic validation checks over generated drafts."""

    def __init__(self, contradiction_service: ContradictionServiceProtocol) -> None:
        self.contradiction_service = contradiction_service

    def validate_draft(self, matter: MatterBrief, draft: DraftOutput) -> ValidationReport:
        """Validate draft against missing facts, contradictions, and unsupported claims."""
        issues: list[ValidationIssue] = []

        placeholders = re.findall(r"\[TBD[^\]]*\]", draft.raw_text)
        if placeholders:
            issues.append(
                ValidationIssue(
                    code="UNRESOLVED_PLACEHOLDERS",
                    message=f"{len(placeholders)} unresolved placeholder(s) found.",
                    severity=ValidationSeverity.WARNING,
                    recommendation="Resolve critical placeholders before filing.",
                )
            )

        if not matter.client_name.value or str(matter.client_name.value).startswith("[TBD"):
            issues.append(
                ValidationIssue(
                    code="MISSING_CLIENT_NAME",
                    message="Client name is unresolved.",
                    severity=ValidationSeverity.ERROR,
                    field_path="client_name",
                )
            )

        contradictions = self.contradiction_service.detect(matter)
        if contradictions:
            issues.append(
                ValidationIssue(
                    code="CONTRADICTIONS_PRESENT",
                    message=f"{len(contradictions)} contradiction(s) detected in extracted matter data.",
                    severity=ValidationSeverity.ERROR,
                    recommendation="Resolve contradictions before final filing.",
                )
            )

        unsupported_present = self._unsupported_claims_present_in_draft(matter, draft.raw_text)
        if unsupported_present:
            issues.append(
                ValidationIssue(
                    code="UNSUPPORTED_CLAIMS_IN_DRAFT",
                    message=f"{len(unsupported_present)} unsupported claim(s) appear in draft text.",
                    severity=ValidationSeverity.ERROR,
                    recommendation="Remove unsupported statements or attach additional evidence.",
                )
            )

        if not draft.sections:
            issues.append(
                ValidationIssue(
                    code="MISSING_STRUCTURED_SECTIONS",
                    message="Draft sections are empty; structured sectioning expected.",
                    severity=ValidationSeverity.WARNING,
                )
            )

        evidence_coverage = self._compute_evidence_coverage(matter)
        draft_completeness = self._compute_draft_completeness(placeholders, matter, unsupported_present)
        template_compliance = self._compute_template_compliance(draft.raw_text, draft.document_type.value)

        return ValidationReport(
            issues=issues,
            unresolved_placeholders=placeholders,
            unsupported_claims=unsupported_present,
            evidence_coverage_score=evidence_coverage,
            draft_completeness_score=draft_completeness,
            template_compliance_score=template_compliance,
        )

    @staticmethod
    def _unsupported_claims_present_in_draft(matter: MatterBrief, draft_text: str) -> list[str]:
        """Return unsupported assertions that are present in rendered draft text."""
        normalized_draft = re.sub(r"\s+", " ", draft_text.lower())
        unsupported: list[str] = []
        for assertion in matter.factual_assertions:
            if assertion.status not in {AssertionStatus.MISSING, AssertionStatus.CONTRADICTED, AssertionStatus.WEAK}:
                continue
            snippet = re.sub(r"\s+", " ", assertion.text.lower()).strip()
            if not snippet:
                continue
            if snippet[:180] in normalized_draft:
                unsupported.append(assertion.text)
        return unsupported

    @staticmethod
    def _compute_evidence_coverage(matter: MatterBrief) -> float:
        """Compute percentage of factual assertions with evidence refs."""
        total = max(len(matter.factual_assertions), 1)
        covered = len([a for a in matter.factual_assertions if a.evidence_refs])
        return round((covered / total) * 100, 2)

    @staticmethod
    def _compute_draft_completeness(
        placeholders: list[str],
        matter: MatterBrief,
        unsupported_present: list[str],
    ) -> float:
        """Compute draft completeness score with penalties."""
        score = 100.0
        score -= min(35.0, len(placeholders) * 4.0)
        score -= min(25.0, len(matter.missing_information) * 5.0)
        score -= min(35.0, len(unsupported_present) * 8.0)
        return max(0.0, round(score, 2))

    @staticmethod
    def _compute_template_compliance(draft_text: str, document_type: str) -> float:
        """Compute heading-marker compliance for document type template."""
        requirements = {
            "generic_petition": ["IN THE COURT OF", "FACTUAL BACKGROUND", "PRAYER", "VERIFICATION"],
            "complaint": ["IN THE COURT OF", "FACTS OF COMPLAINT", "CAUSE OF ACTION", "PRAYER"],
            "affidavit": ["AFFIDAVIT", "STATEMENT", "VERIFICATION"],
            "legal_notice": ["LEGAL NOTICE", "NOTICE FACTS", "DEMAND", "NOTICE PERIOD"],
        }
        required_markers = requirements.get(document_type, requirements["generic_petition"])
        upper = draft_text.upper()
        hits = sum(1 for marker in required_markers if marker in upper)
        return round((hits / len(required_markers)) * 100, 2)
