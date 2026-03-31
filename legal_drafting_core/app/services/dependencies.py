"""Dependency providers for API route injection."""

from __future__ import annotations

from functools import lru_cache

from app.config import Settings, get_settings
from app.services.contradiction_service import ContradictionService
from app.services.drafting_service import DraftingService
from app.services.extraction_service import ExtractionService
from app.services.export_service import ExportService
from app.services.ingestion_service import IngestionService
from app.services.llm_extraction_adapter import LLMExtractionAdapter
from app.services.llm_service import LLMService
from app.services.parser_service import DocumentParserService, NoopOCREngine
from app.services.question_service import QuestionService
from app.services.retrieval_service import RetrievalService
from app.services.store import InMemoryStore
from app.services.validation_service import ValidationService


@lru_cache(maxsize=1)
def get_store() -> InMemoryStore:
    """Provide singleton in-memory store for MVP."""
    return InMemoryStore()


@lru_cache(maxsize=1)
def get_llm_service() -> LLMService:
    """Provide LLM service implementation."""
    settings = get_settings()
    return LLMService(settings=settings)


@lru_cache(maxsize=1)
def get_parser_service() -> DocumentParserService:
    """Provide document parser service with OCR fallback abstraction."""
    return DocumentParserService(ocr_engine=NoopOCREngine())


@lru_cache(maxsize=1)
def get_llm_extraction_adapter() -> LLMExtractionAdapter:
    """Provide mockable extraction adapter."""
    return LLMExtractionAdapter(llm=get_llm_service())


@lru_cache(maxsize=1)
def get_ingestion_service() -> IngestionService:
    """Provide ingestion service."""
    return IngestionService(settings=get_settings(), store=get_store(), parser=get_parser_service())


@lru_cache(maxsize=1)
def get_extraction_service() -> ExtractionService:
    """Provide extraction service."""
    return ExtractionService(
        settings=get_settings(),
        store=get_store(),
        extraction_adapter=get_llm_extraction_adapter(),
        contradiction_service=get_contradiction_service(),
    )


@lru_cache(maxsize=1)
def get_retrieval_service() -> RetrievalService:
    """Provide retrieval service."""
    return RetrievalService(store=get_store())


@lru_cache(maxsize=1)
def get_question_service() -> QuestionService:
    """Provide follow-up question service."""
    return QuestionService(contradiction_service=get_contradiction_service())


@lru_cache(maxsize=1)
def get_drafting_service() -> DraftingService:
    """Provide drafting service."""
    return DraftingService(settings=get_settings(), store=get_store())


@lru_cache(maxsize=1)
def get_validation_service() -> ValidationService:
    """Provide validation service."""
    return ValidationService(contradiction_service=get_contradiction_service())


@lru_cache(maxsize=1)
def get_export_service() -> ExportService:
    """Provide export service."""
    return ExportService(settings=get_settings(), store=get_store())


@lru_cache(maxsize=1)
def get_contradiction_service() -> ContradictionService:
    """Provide contradiction detection service."""
    return ContradictionService()


def get_app_settings() -> Settings:
    """Provide app settings for FastAPI dependency injection."""
    return get_settings()
