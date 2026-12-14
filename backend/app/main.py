"""Minimal FastAPI entry point for Phase 01 setup verification."""

from fastapi import FastAPI

from app.core.config import settings

app = FastAPI(
    title=settings.project_name,
    debug=settings.debug,
    version="0.1.0",
)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return basic service health and Phase 01 setup status."""
    return {
        "status": "ok",
        "project": settings.project_name,
        "phase": settings.phase,
    }
