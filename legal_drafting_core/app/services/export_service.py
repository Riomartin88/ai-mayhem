"""Export service for JSON, Markdown, TXT, and DOCX draft artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from docx import Document

from app.config import Settings
from app.models.schemas import DraftOutput, ExportArtifact, MatterBrief
from app.services.interfaces import ExportServiceProtocol
from app.services.store import InMemoryStore


class ExportService(ExportServiceProtocol):
    """Creates exportable legal drafting artifacts to local storage."""

    def __init__(self, settings: Settings, store: InMemoryStore) -> None:
        self.settings = settings
        self.store = store

    def export_json(self, matter: MatterBrief, draft: DraftOutput | None = None) -> str:
        """Return JSON string for a full matter packet."""
        packet = {
            "matter": matter.model_dump(mode="json"),
            "draft": draft.model_dump(mode="json") if draft else None,
            "evidence_map": self._build_evidence_map(matter),
        }
        return json.dumps(packet, indent=2, ensure_ascii=False)

    def export_json_artifact(self, matter: MatterBrief, draft: DraftOutput | None = None) -> ExportArtifact:
        """Persist JSON packet and return artifact metadata."""
        content = self.export_json(matter, draft)
        file_path = self._generated_file_path(matter.matter_id, "json")
        file_path.write_text(content, encoding="utf-8")
        return ExportArtifact(
            matter_id=matter.matter_id,
            format="json",
            file_path=str(file_path),
            content=content,
        )

    def export_markdown(self, matter: MatterBrief, draft: DraftOutput) -> ExportArtifact:
        """Persist markdown draft with structured sections and metadata."""
        lines = [
            f"# Draft - Matter {matter.matter_id}",
            "",
            f"- Document Type: `{draft.document_type.value}`",
            f"- Template Used: `{draft.template_used}`",
            f"- Unsupported Claims Flagged: `{len(draft.unsupported_claims)}`",
            f"- Unresolved Placeholders: `{len(draft.placeholders)}`",
            "",
        ]
        for section in draft.sections:
            lines.append(f"## {section.heading}")
            lines.append("")
            lines.append(section.content.strip())
            lines.append("")

        markdown_content = "\n".join(lines).strip() + "\n"
        file_path = self._generated_file_path(matter.matter_id, "md")
        file_path.write_text(markdown_content, encoding="utf-8")
        return ExportArtifact(
            matter_id=matter.matter_id,
            format="markdown",
            file_path=str(file_path),
            content=markdown_content,
        )

    def export_text(self, matter: MatterBrief, draft: DraftOutput) -> ExportArtifact:
        """Persist plain-text draft output."""
        file_path = self._generated_file_path(matter.matter_id, "txt")
        file_path.write_text(draft.raw_text, encoding="utf-8")
        return ExportArtifact(
            matter_id=matter.matter_id,
            format="text",
            file_path=str(file_path),
            content=draft.raw_text,
        )

    def export_docx(self, matter: MatterBrief, draft: DraftOutput) -> ExportArtifact:
        """Persist DOCX draft output with simple section-level formatting."""
        file_path = self._generated_file_path(matter.matter_id, "docx")
        document = Document()

        document.add_heading(f"Draft - Matter {matter.matter_id}", level=1)
        document.add_paragraph(f"Document Type: {draft.document_type.value}")
        document.add_paragraph(f"Template: {draft.template_used}")

        for section in draft.sections:
            document.add_heading(section.heading, level=2)
            for line in section.content.splitlines():
                if line.strip():
                    document.add_paragraph(line)
                else:
                    document.add_paragraph("")

        if draft.unsupported_claims:
            document.add_heading("Unsupported Claims Flagged", level=2)
            for claim in draft.unsupported_claims:
                document.add_paragraph(claim, style="List Bullet")

        if draft.placeholders:
            document.add_heading("Unresolved Placeholders", level=2)
            for placeholder in draft.placeholders:
                document.add_paragraph(placeholder, style="List Bullet")

        document.save(str(file_path))
        return ExportArtifact(
            matter_id=matter.matter_id,
            format="docx",
            file_path=str(file_path),
            metadata={
                "template_used": draft.template_used,
                "unsupported_claim_count": len(draft.unsupported_claims),
                "placeholder_count": len(draft.placeholders),
            },
        )

    def _generated_file_path(self, matter_id: str, extension: str) -> Path:
        """Create deterministic generated artifact path for a matter id."""
        self.settings.generated_path.mkdir(parents=True, exist_ok=True)
        filename = f"{matter_id}_draft.{extension}"
        return self.settings.generated_path / filename

    @staticmethod
    def _build_evidence_map(matter: MatterBrief) -> list[dict[str, object]]:
        """Build compact evidence map from factual assertions."""
        evidence_map: list[dict[str, object]] = []
        for assertion in matter.factual_assertions:
            evidence_map.append(
                {
                    "assertion_id": assertion.id,
                    "assertion_text": assertion.text,
                    "status": assertion.status.value,
                    "evidence_refs": [ref.model_dump(mode="json") for ref in assertion.evidence_refs],
                }
            )
        return evidence_map

