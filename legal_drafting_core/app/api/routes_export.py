"""Export routes for JSON, Markdown, and DOCX artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from app.services.dependencies import get_export_service, get_extraction_service, get_store
from app.services.export_service import ExportService
from app.services.extraction_service import ExtractionService
from app.services.store import InMemoryStore

router = APIRouter()


@router.get("/matter/{matter_id}/export/json", response_model=dict[str, object])
def export_json(
    matter_id: str,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    export_service: ExportService = Depends(get_export_service),
    store: InMemoryStore = Depends(get_store),
) -> JSONResponse:
    """Export matter packet and latest draft as JSON response payload."""
    matter = extraction_service.get_matter(matter_id)
    draft = store.get_draft_for_matter(matter_id)
    artifact = export_service.export_json_artifact(matter=matter, draft=draft)
    return JSONResponse(content=json.loads(artifact.content or "{}"))


@router.get("/matter/{matter_id}/export/markdown")
def export_markdown(
    matter_id: str,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    export_service: ExportService = Depends(get_export_service),
    store: InMemoryStore = Depends(get_store),
) -> PlainTextResponse:
    """Export latest draft as markdown content."""
    matter = extraction_service.get_matter(matter_id)
    draft = store.get_draft_for_matter(matter_id)
    if draft is None:
        raise HTTPException(status_code=400, detail="Draft not found. Generate draft before export.")
    artifact = export_service.export_markdown(matter=matter, draft=draft)
    return PlainTextResponse(content=artifact.content or "", media_type="text/markdown")


@router.get("/matter/{matter_id}/export/docx")
def export_docx(
    matter_id: str,
    extraction_service: ExtractionService = Depends(get_extraction_service),
    export_service: ExportService = Depends(get_export_service),
    store: InMemoryStore = Depends(get_store),
) -> FileResponse:
    """Export latest draft as DOCX file."""
    matter = extraction_service.get_matter(matter_id)
    draft = store.get_draft_for_matter(matter_id)
    if draft is None:
        raise HTTPException(status_code=400, detail="Draft not found. Generate draft before export.")
    artifact = export_service.export_docx(matter=matter, draft=draft)
    if not artifact.file_path:
        raise HTTPException(status_code=500, detail="DOCX export failed.")
    path = Path(artifact.file_path)
    return FileResponse(
        path=str(path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=path.name,
    )
