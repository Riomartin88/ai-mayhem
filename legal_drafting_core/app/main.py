"""FastAPI bootstrap for the legal drafting core module."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes_draft import router as draft_router
from app.api.routes_export import router as export_router
from app.api.routes_health import router as health_router
from app.api.routes_matter import router as matter_router
from app.api.routes_ui import router as ui_router
from app.api.routes_upload import router as upload_router
from app.config import get_settings


def configure_logging(level: str) -> None:
    """Configure root logging with a concise format."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize core resources on startup."""
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.ensure_directories()
    logging.getLogger(__name__).info("Application initialized for environment: %s", settings.app_env)
    yield


def create_app() -> FastAPI:
    """Create and configure FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        debug=settings.debug,
        version="0.1.0",
        lifespan=lifespan,
        description=(
            "Core workflow backend for advocate-facing evidence-grounded legal drafting."
        ),
    )

    app.include_router(health_router, prefix=settings.api_prefix, tags=["health"])
    app.include_router(upload_router, prefix=settings.api_prefix, tags=["upload"])
    app.include_router(matter_router, prefix=settings.api_prefix, tags=["matter"])
    app.include_router(draft_router, prefix=settings.api_prefix, tags=["draft"])
    app.include_router(export_router, prefix=settings.api_prefix, tags=["export"])
    app.include_router(ui_router, tags=["ui"])
    app.mount("/static", StaticFiles(directory=str(settings.static_path)), name="static")
    return app


app = create_app()
