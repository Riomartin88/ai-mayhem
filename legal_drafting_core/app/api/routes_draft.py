"""Draft routes for controlled template generation and validation."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.schemas import DraftOutput, DraftRequest
from app.services.dependencies import (
    get_drafting_service,
    get_extraction_service,
    get_validation_service,
)
from app.services.drafting_service import DraftingService
from app.services.extraction_service import ExtractionService
from app.services.validation_service import ValidationService

router = APIRouter()


@router.post("/matter/{matter_id}/draft", response_model=DraftOutput)
def generate_draft(
    matter_id: str,
    request: DraftRequest,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    drafting_service: DraftingService = Depends(get_drafting_service),
    validation_service: ValidationService = Depends(get_validation_service),
) -> DraftOutput:
    """Generate a formal draft and return validation report."""
    matter = extraction_service.get_matter(matter_id)
    draft = drafting_service.generate_draft(matter=matter, request=request)
    report = validation_service.validate_draft(matter=matter, draft=draft)
    draft.validation_report = report
    draft.validation_issues = report.issues
    draft.unsupported_claims = list(dict.fromkeys([*draft.unsupported_claims, *report.unsupported_claims]))
    return draft
