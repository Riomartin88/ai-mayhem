"""Health route for liveness checks."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    """Return basic health metadata."""
    return {"status": "ok", "timestamp_utc": datetime.utcnow().isoformat()}

