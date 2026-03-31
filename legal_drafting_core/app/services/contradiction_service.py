"""Contradiction detection service for extracted matter briefs."""

from __future__ import annotations

import re
from collections import defaultdict

from app.models.schemas import (
    ContradictionItem,
    EvidenceRef,
    MatterBrief,
    ValidationSeverity,
)
from app.services.interfaces import ContradictionServiceProtocol


class ContradictionService(ContradictionServiceProtocol):
    """Detect field-level contradictions using deterministic rules."""

    def detect(self, matter: MatterBrief) -> list[ContradictionItem]:
        """Detect contradictions across names, chronology, and references."""
        detected: list[ContradictionItem] = []
        detected.extend(self._detect_party_conflicts(matter))
        detected.extend(self._detect_chronology_date_conflicts(matter))
        detected.extend(self._detect_police_reference_date_conflicts(matter))
        return self._merge_with_existing(matter.contradictions, detected)

    def _detect_party_conflicts(self, matter: MatterBrief) -> list[ContradictionItem]:
        """Flag conflicts where client name appears among opposing parties."""
        client_name = str(matter.client_name.value or "").strip()
        if not client_name or client_name.startswith("[TBD"):
            return []

        client_norm = self._normalize_name(client_name)
        conflicts = []
        for party in matter.opposing_parties:
            if self._normalize_name(party.name) == client_norm:
                conflicts.append(party)

        if not conflicts:
            return []

        return [
            ContradictionItem(
                description="Client name appears in opposing party list.",
                field_paths=["client_name", "opposing_parties"],
                severity=ValidationSeverity.ERROR,
                evidence_side_a=matter.client_name.evidence_refs[:2],
                evidence_side_b=[e for c in conflicts for e in c.evidence_refs[:1]],
                resolution_needed="Confirm party identities and roles before drafting.",
            )
        ]

    def _detect_chronology_date_conflicts(self, matter: MatterBrief) -> list[ContradictionItem]:
        """Flag same event description mapped to multiple distinct dates."""
        grouped: dict[str, set[str]] = defaultdict(set)
        evidence_by_key: dict[tuple[str, str], list[EvidenceRef]] = {}

        for item in matter.chronology:
            description = self._normalize_event(item.description)
            date_value = (item.event_date or "").strip()
            if not description or not date_value:
                continue
            grouped[description].add(date_value)
            evidence_by_key[(description, date_value)] = item.evidence_refs

        contradictions: list[ContradictionItem] = []
        for description, dates in grouped.items():
            if len(dates) <= 1:
                continue
            ordered_dates = sorted(dates)
            date_a = ordered_dates[0]
            date_b = ordered_dates[1]
            contradictions.append(
                ContradictionItem(
                    description=(
                        f"Event '{description[:80]}' appears with conflicting dates "
                        f"{date_a} and {date_b}."
                    ),
                    field_paths=["chronology"],
                    severity=ValidationSeverity.WARNING,
                    evidence_side_a=evidence_by_key.get((description, date_a), [])[:2],
                    evidence_side_b=evidence_by_key.get((description, date_b), [])[:2],
                    resolution_needed="Confirm the correct event date from source documents.",
                )
            )
        return contradictions

    def _detect_police_reference_date_conflicts(self, matter: MatterBrief) -> list[ContradictionItem]:
        """Flag a police reference id mapped to more than one date."""
        grouped_dates: dict[str, set[str]] = defaultdict(set)
        ref_evidence: dict[tuple[str, str], list[EvidenceRef]] = {}
        combined_refs = [*matter.prior_complaints, *matter.police_references]

        for reference in combined_refs:
            ref_id = (
                reference.fir_number
                or reference.complaint_number
                or reference.diary_number
                or ""
            ).strip()
            if not ref_id:
                continue
            date_value = (reference.reference_date or "").strip()
            if not date_value:
                continue
            grouped_dates[ref_id].add(date_value)
            ref_evidence[(ref_id, date_value)] = reference.evidence_refs

        contradictions: list[ContradictionItem] = []
        for ref_id, dates in grouped_dates.items():
            if len(dates) <= 1:
                continue
            ordered_dates = sorted(dates)
            date_a = ordered_dates[0]
            date_b = ordered_dates[1]
            contradictions.append(
                ContradictionItem(
                    description=f"Police reference '{ref_id}' has conflicting dates {date_a} and {date_b}.",
                    field_paths=["police_references", "prior_complaints"],
                    severity=ValidationSeverity.WARNING,
                    evidence_side_a=ref_evidence.get((ref_id, date_a), [])[:2],
                    evidence_side_b=ref_evidence.get((ref_id, date_b), [])[:2],
                    resolution_needed="Verify police reference date from certified records.",
                )
            )
        return contradictions

    def _merge_with_existing(
        self,
        existing: list[ContradictionItem],
        detected: list[ContradictionItem],
    ) -> list[ContradictionItem]:
        """Merge existing and newly detected contradictions without duplicates."""
        merged: list[ContradictionItem] = []
        seen: set[str] = set()
        for item in [*existing, *detected]:
            key = f"{item.description.lower()}|{'/'.join(item.field_paths)}"
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
        return merged

    @staticmethod
    def _normalize_name(name: str) -> str:
        """Normalize name for fuzzy equality checks."""
        return re.sub(r"\s+", " ", name.lower()).strip(" .")

    @staticmethod
    def _normalize_event(text: str) -> str:
        """Normalize chronology descriptions while removing date-like tokens."""
        normalized = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", text.lower())
        normalized = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", "", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized

