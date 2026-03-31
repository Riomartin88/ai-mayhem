"""Upload routes for document ingestion."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.models.schemas import UploadSummaryResponse
from app.services.dependencies import get_ingestion_service
from app.services.ingestion_service import IngestionService

router = APIRouter()


@router.post("/upload", response_model=UploadSummaryResponse)
async def upload_documents(
    files: list[UploadFile] = File(...),
    ingestion_service: IngestionService = Depends(get_ingestion_service),
) -> UploadSummaryResponse:
    """Accept multiple files and run ingestion pipeline."""
    return await ingestion_service.ingest_files(files)

