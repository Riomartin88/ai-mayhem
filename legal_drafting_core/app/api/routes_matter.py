"""Matter routes for brief creation, retrieval, and follow-up workflow."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.models.schemas import (
    CreateMatterRequest,
    CreateMatterResponse,
    FollowUpAnswersRequest,
    FollowUpQuestionsResponse,
    MatterBrief,
)
from app.services.dependencies import get_extraction_service, get_question_service
from app.services.extraction_service import ExtractionService
from app.services.question_service import QuestionService

router = APIRouter()


@router.post("/matter/create-from-upload", response_model=CreateMatterResponse)
def create_matter_from_upload(
    request: CreateMatterRequest,
    extraction_service: ExtractionService = Depends(get_extraction_service),
) -> CreateMatterResponse:
    """Build initial matter brief from uploaded file ids."""
    matter = extraction_service.create_matter_from_uploads(request)
    return CreateMatterResponse(matter_id=matter.matter_id, summary=matter)


@router.get("/matter/{matter_id}", response_model=MatterBrief)
def get_matter(
    matter_id: str,
    extraction_service: ExtractionService = Depends(get_extraction_service),
) -> MatterBrief:
    """Return structured matter brief."""
    return extraction_service.get_matter(matter_id)


@router.post("/matter/{matter_id}/questions", response_model=FollowUpQuestionsResponse)
def get_followup_questions(
    matter_id: str,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    question_service: QuestionService = Depends(get_question_service),
) -> FollowUpQuestionsResponse:
    """Generate targeted missing-information questions for a matter."""
    matter = extraction_service.get_matter(matter_id)
    questions = question_service.generate_questions(matter)
    return FollowUpQuestionsResponse(matter_id=matter_id, questions=questions)


@router.post("/matter/{matter_id}/answers", response_model=MatterBrief)
def submit_followup_answers(
    matter_id: str,
    request: FollowUpAnswersRequest,
    extraction_service: ExtractionService = Depends(get_extraction_service),
) -> MatterBrief:
    """Merge user-provided follow-up answers into matter brief."""
    return extraction_service.merge_followup_answers(matter_id, request.answers)

