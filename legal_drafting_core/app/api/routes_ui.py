"""Minimal review UI routes for advocate-facing workflow testing."""

from __future__ import annotations

import json
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.models.schemas import CreateMatterRequest, DocumentType, DraftRequest, UploadedFileRecord
from app.services.dependencies import (
    get_drafting_service,
    get_extraction_service,
    get_ingestion_service,
    get_question_service,
    get_store,
    get_validation_service,
)
from app.services.drafting_service import DraftingService
from app.services.extraction_service import ExtractionService
from app.services.ingestion_service import IngestionService
from app.services.question_service import QuestionService
from app.services.store import InMemoryStore
from app.services.validation_service import ValidationService

LOGGER = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory=str(get_settings().templates_path))


@router.get("/", response_class=HTMLResponse, name="ui_home")
def home(
    request: Request,
    store: InMemoryStore = Depends(get_store),
) -> HTMLResponse:
    """Render upload and matter creation entry page."""
    uploaded_ids = _parse_ids(request.query_params.get("uploaded_ids"))
    uploaded_files = _resolve_uploaded_files(store=store, uploaded_ids=uploaded_ids)
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "uploaded_files": uploaded_files,
            "uploaded_ids_csv": ",".join(file.id for file in uploaded_files),
            "flash_message": request.query_params.get("flash"),
            "flash_level": request.query_params.get("level", "info"),
        },
    )


@router.post("/ui/upload", name="ui_upload")
async def upload_for_ui(
    request: Request,
    files: list[UploadFile] = File(...),
    existing_uploaded_ids: str = Form(default=""),
    ingestion_service: IngestionService = Depends(get_ingestion_service),
) -> RedirectResponse:
    """Upload files using existing ingestion service, then redirect to UI home."""
    existing_ids = _parse_ids(existing_uploaded_ids)
    try:
        summary = await ingestion_service.ingest_files(files)
        new_ids = [item.id for item in summary.uploaded_files]
        merged_ids = _merge_unique(existing_ids, new_ids)
        return _redirect_with_query(
            request=request,
            path="/",
            params={
                "uploaded_ids": ",".join(merged_ids),
                "flash": f"Uploaded {summary.total_files} file(s). Duplicates: {summary.duplicate_files}.",
                "level": "success",
            },
        )
    except Exception as exc:  # pragma: no cover - defensive UI path
        LOGGER.exception("UI upload failed: %s", exc)
        return _redirect_with_query(
            request=request,
            path="/",
            params={
                "uploaded_ids": ",".join(existing_ids),
                "flash": f"Upload failed: {exc}",
                "level": "error",
            },
        )


@router.post("/ui/matter/create", name="ui_create_matter")
def create_matter_from_ui(
    request: Request,
    uploaded_ids: str = Form(default=""),
    case_type_hint: str = Form(default=""),
    jurisdiction_hint: str = Form(default=""),
    language_hint: str = Form(default=""),
    extraction_service: ExtractionService = Depends(get_extraction_service),
) -> RedirectResponse:
    """Create matter from uploaded file ids and redirect to matter review page."""
    file_ids = _parse_ids(uploaded_ids)
    if not file_ids:
        return _redirect_with_query(
            request=request,
            path="/",
            params={"flash": "Please upload at least one file first.", "level": "warning"},
        )

    try:
        matter = extraction_service.create_matter_from_uploads(
            CreateMatterRequest(
                file_ids=file_ids,
                case_type_hint=case_type_hint.strip() or None,
                jurisdiction_hint=jurisdiction_hint.strip() or None,
                language_hint=language_hint.strip() or None,
            )
        )
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter.matter_id}",
            params={"flash": "Matter created successfully.", "level": "success"},
        )
    except Exception as exc:  # pragma: no cover - defensive UI path
        LOGGER.exception("Matter creation failed in UI: %s", exc)
        return _redirect_with_query(
            request=request,
            path="/",
            params={"uploaded_ids": ",".join(file_ids), "flash": f"Matter creation failed: {exc}", "level": "error"},
        )


@router.get("/ui/matter/{matter_id}", response_class=HTMLResponse, name="ui_matter_review")
def matter_review(
    matter_id: str,
    request: Request,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    question_service: QuestionService = Depends(get_question_service),
    store: InMemoryStore = Depends(get_store),
) -> HTMLResponse:
    """Render matter review page with extraction output and follow-up workflow."""
    try:
        matter = extraction_service.get_matter(matter_id)
    except Exception as exc:  # pragma: no cover - UI safety path
        LOGGER.warning("Matter review failed for %s: %s", matter_id, exc)
        return _redirect_with_query(
            request=request,
            path="/",
            params={"flash": f"Matter not found or unavailable: {matter_id}", "level": "error"},
        )
    questions = question_service.generate_questions(matter)
    draft = store.get_draft_for_matter(matter_id)
    return templates.TemplateResponse(
        request=request,
        name="matter_review.html",
        context={
            "matter": matter,
            "questions": questions,
            "draft": draft,
            "flash_message": request.query_params.get("flash"),
            "flash_level": request.query_params.get("level", "info"),
            "raw_json": json.dumps(matter.model_dump(mode="json"), indent=2, ensure_ascii=False),
        },
    )


@router.post("/ui/matter/{matter_id}/answers", name="ui_submit_answers")
async def submit_answers(
    matter_id: str,
    request: Request,
    extraction_service: ExtractionService = Depends(get_extraction_service),
) -> RedirectResponse:
    """Submit follow-up answers and refresh matter review."""
    form_data = await request.form()
    answers: dict[str, str] = {}
    for key, value in form_data.items():
        if key.startswith("answer__"):
            answer_key = key.replace("answer__", "", 1)
            answer_value = str(value).strip()
            if answer_value:
                answers[answer_key] = answer_value

    if not answers:
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": "No answers submitted.", "level": "warning"},
        )

    try:
        extraction_service.merge_followup_answers(matter_id=matter_id, answers=answers)
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": f"Saved {len(answers)} follow-up answer(s).", "level": "success"},
        )
    except Exception as exc:  # pragma: no cover - UI safety path
        LOGGER.warning("Failed to save answers for %s: %s", matter_id, exc)
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": f"Could not save answers: {exc}", "level": "error"},
        )


@router.post("/ui/matter/{matter_id}/draft", name="ui_generate_draft")
def generate_draft_from_ui(
    matter_id: str,
    request: Request,
    document_type: str = Form(...),
    template_name: str = Form(default=""),
    drafting_notes: str = Form(default=""),
    include_internal_citations: str | None = Form(default=None),
    extraction_service: ExtractionService = Depends(get_extraction_service),
    drafting_service: DraftingService = Depends(get_drafting_service),
    validation_service: ValidationService = Depends(get_validation_service),
    store: InMemoryStore = Depends(get_store),
) -> RedirectResponse:
    """Generate draft and redirect to draft review page."""
    try:
        draft_request = DraftRequest(
            document_type=DocumentType(document_type),
            template_name=template_name.strip() or None,
            drafting_preferences={"notes": drafting_notes.strip()} if drafting_notes.strip() else {},
            include_internal_citations=bool(include_internal_citations),
        )
    except ValueError:
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": "Invalid draft type selected.", "level": "error"},
        )

    try:
        matter = extraction_service.get_matter(matter_id)
        draft = drafting_service.generate_draft(matter=matter, request=draft_request)
        report = validation_service.validate_draft(matter=matter, draft=draft)
        draft.validation_report = report
        draft.validation_issues = report.issues
        draft.unsupported_claims = list(dict.fromkeys([*draft.unsupported_claims, *report.unsupported_claims]))
        store.save_draft(draft)

        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}/draft",
            params={"flash": "Draft generated successfully.", "level": "success"},
        )
    except Exception as exc:  # pragma: no cover - UI safety path
        LOGGER.warning("Draft generation failed for %s: %s", matter_id, exc)
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": f"Draft generation failed: {exc}", "level": "error"},
        )


@router.get("/ui/matter/{matter_id}/draft", response_class=HTMLResponse, name="ui_draft_review")
def draft_review(
    matter_id: str,
    request: Request,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    validation_service: ValidationService = Depends(get_validation_service),
    store: InMemoryStore = Depends(get_store),
) -> HTMLResponse:
    """Render draft review page with validation and export actions."""
    try:
        matter = extraction_service.get_matter(matter_id)
    except Exception as exc:  # pragma: no cover - UI safety path
        LOGGER.warning("Draft review failed for %s: %s", matter_id, exc)
        return _redirect_with_query(
            request=request,
            path="/",
            params={"flash": f"Matter not found or unavailable: {matter_id}", "level": "error"},
        )
    draft = store.get_draft_for_matter(matter_id)
    if draft is None:
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": "No draft found. Generate one first.", "level": "warning"},
        )

    if draft.validation_report is None:
        report = validation_service.validate_draft(matter=matter, draft=draft)
        draft.validation_report = report
        draft.validation_issues = report.issues
        draft.unsupported_claims = list(dict.fromkeys([*draft.unsupported_claims, *report.unsupported_claims]))
        store.save_draft(draft)

    return templates.TemplateResponse(
        request=request,
        name="draft_review.html",
        context={
            "matter": matter,
            "draft": draft,
            "flash_message": request.query_params.get("flash"),
            "flash_level": request.query_params.get("level", "info"),
            "draft_raw_json": json.dumps(draft.model_dump(mode="json"), indent=2, ensure_ascii=False),
            "matter_raw_json": json.dumps(matter.model_dump(mode="json"), indent=2, ensure_ascii=False),
            "api_prefix": get_settings().api_prefix,
        },
    )


@router.get("/ui/matter/{matter_id}/debug", response_class=HTMLResponse, name="ui_matter_debug")
def matter_debug(
    matter_id: str,
    request: Request,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    store: InMemoryStore = Depends(get_store),
) -> HTMLResponse:
    """Render raw debug JSON for matter and latest draft."""
    try:
        matter = extraction_service.get_matter(matter_id)
    except Exception as exc:  # pragma: no cover - UI safety path
        LOGGER.warning("Debug view failed for %s: %s", matter_id, exc)
        return _redirect_with_query(
            request=request,
            path="/",
            params={"flash": f"Matter not found or unavailable: {matter_id}", "level": "error"},
        )
    draft = store.get_draft_for_matter(matter_id)
    return templates.TemplateResponse(
        request=request,
        name="debug_view.html",
        context={
            "matter": matter,
            "draft": draft,
            "matter_raw_json": json.dumps(matter.model_dump(mode="json"), indent=2, ensure_ascii=False),
            "draft_raw_json": json.dumps(draft.model_dump(mode="json"), indent=2, ensure_ascii=False) if draft else "",
        },
    )


@router.post("/ui/matter/{matter_id}/rerun-extraction", name="ui_rerun_extraction")
def rerun_extraction(
    matter_id: str,
    request: Request,
    extraction_service: ExtractionService = Depends(get_extraction_service),
) -> RedirectResponse:
    """Re-run extraction using existing matter source documents."""
    try:
        old_matter = extraction_service.get_matter(matter_id)
    except Exception as exc:  # pragma: no cover - UI safety path
        LOGGER.warning("Re-run extraction failed for %s: %s", matter_id, exc)
        return _redirect_with_query(
            request=request,
            path="/",
            params={"flash": f"Matter not found or unavailable: {matter_id}", "level": "error"},
        )
    file_ids = [document.id for document in old_matter.source_documents]
    if not file_ids:
        return _redirect_with_query(
            request=request,
            path=f"/ui/matter/{matter_id}",
            params={"flash": "No source documents available for re-run.", "level": "warning"},
        )

    new_matter = extraction_service.create_matter_from_uploads(
        CreateMatterRequest(
            file_ids=file_ids,
            case_type_hint=_clean_hint(old_matter.case_type_candidate.value),
            jurisdiction_hint=_clean_hint(old_matter.jurisdiction.value),
            language_hint=_clean_hint(old_matter.language.value),
        )
    )
    return _redirect_with_query(
        request=request,
        path=f"/ui/matter/{new_matter.matter_id}",
        params={"flash": f"Extraction re-run completed. New matter id: {new_matter.matter_id}", "level": "success"},
    )


def _clean_hint(value: object) -> str | None:
    """Return non-placeholder text hint value."""
    text = str(value or "").strip()
    if not text or text.startswith("[TBD"):
        return None
    return text


def _parse_ids(raw_value: str | None) -> list[str]:
    """Parse comma-separated id list from query or form fields."""
    if not raw_value:
        return []
    values = [item.strip() for item in raw_value.split(",")]
    return [item for item in values if item]


def _merge_unique(existing: list[str], incoming: list[str]) -> list[str]:
    """Merge ID lists while preserving order and uniqueness."""
    merged: list[str] = []
    seen: set[str] = set()
    for item in [*existing, *incoming]:
        if item in seen:
            continue
        seen.add(item)
        merged.append(item)
    return merged


def _resolve_uploaded_files(store: InMemoryStore, uploaded_ids: list[str]) -> list[UploadedFileRecord]:
    """Resolve uploaded file records for UI rendering."""
    records = []
    for file_id in uploaded_ids:
        file_record = store.get_file(file_id)
        if file_record is not None:
            records.append(file_record)
    return records


def _redirect_with_query(request: Request, path: str, params: dict[str, str]) -> RedirectResponse:
    """Redirect with query parameters while preserving simple flash messaging."""
    _ = request
    query = urlencode({key: value for key, value in params.items() if value})
    location = path if not query else f"{path}?{query}"
    return RedirectResponse(url=location, status_code=303)
