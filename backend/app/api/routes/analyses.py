"""Phase 11 REST endpoints connecting the React dashboard to LangGraph analyses."""

from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.api.routes.images import _read_upload_with_limit
from app.core.config import Settings, get_settings
from app.services.analysis_service import (
    cancel_analysis,
    delete_analysis,
    get_analysis,
    get_analysis_status,
    list_analyses,
    start_analysis,
)

router = APIRouter(prefix="/api", tags=["Analyses"])


@router.post("/analyze")
async def create_analysis(
    file: UploadFile = File(...),
    website_url: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Upload a screenshot (with optional URL) and start the backend analysis workflow."""
    try:
        data = await _read_upload_with_limit(file, settings.max_image_size_bytes)
    finally:
        await file.close()

    record = start_analysis(
        data,
        file.filename,
        website_url=website_url,
        settings=settings,
        run_in_background=True,
    )
    return {
        "success": True,
        "analysis_id": record["analysis_id"],
        "status": record["status"],
        "mode": record["mode"],
        "image": record["image"],
        "preview_url": record["preview_url"],
        "website_url": record["website_url"],
        "steps": record["steps"],
        "created_at": record["created_at"],
    }


@router.get("/analyses")
def get_all_analyses(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return dashboard overview statistics and history list of analyses."""
    return list_analyses(settings=settings)


@router.get("/analyses/{analysis_id}")
def get_analysis_detail(
    analysis_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return full details and validated results for a specific analysis."""
    return get_analysis(analysis_id, settings=settings)


@router.get("/analyses/{analysis_id}/status")
def get_analysis_progress(
    analysis_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return live execution status and per-step states for a running analysis."""
    return get_analysis_status(analysis_id, settings=settings)


@router.post("/analyses/{analysis_id}/cancel")
def cancel_running_analysis(
    analysis_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Cancel an active queued or running analysis."""
    return cancel_analysis(analysis_id, settings=settings)


@router.delete("/analyses/{analysis_id}")
def remove_analysis(
    analysis_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Delete a stored analysis record."""
    return delete_analysis(analysis_id, settings=settings)
