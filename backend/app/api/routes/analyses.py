"""Phase 11 REST endpoints connecting the React dashboard to LangGraph analyses."""

from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

from app.api.routes.images import _read_upload_with_limit
from app.core.config import Settings, get_settings
from app.reporting import ReportManager
from app.services.agent_credentials import AgentCredentialManager
from app.services.analysis_service import (
    cancel_analysis,
    delete_analysis,
    get_analysis,
    get_analysis_status,
    list_analyses,
    start_analysis,
)

router = APIRouter(prefix="/api", tags=["Analyses"])


@router.get("/system/agents-status")
def get_agents_api_status(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return secret-safe per-agent API key configuration, model, and budget statuses."""
    statuses = AgentCredentialManager(settings).get_public_statuses()
    return {
        "success": True,
        "agents": statuses,
        "total_agents": len(statuses),
        "dedicated_keys_count": sum(1 for a in statuses if a["has_dedicated_key"]),
    }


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


@router.get("/analyses/{analysis_id}/report/json")
def download_json_report(
    analysis_id: str,
    download: bool = Query(default=False),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Return or download the validated UTF-8 JSON report for an analysis."""
    json_path = ReportManager(settings=settings).get_json_report_path(analysis_id)
    content = json_path.read_text(encoding="utf-8")
    headers = (
        {"Content-Disposition": f'attachment; filename="report_{analysis_id}.json"'}
        if download
        else {}
    )
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers=headers,
    )


@router.get("/analyses/{analysis_id}/report/html")
def view_or_download_html_report(
    analysis_id: str,
    download: bool = Query(default=False),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    """Render or download the formatted UTF-8 HTML report for an analysis."""
    html_path = ReportManager(settings=settings).get_html_report_path(analysis_id)
    content = html_path.read_text(encoding="utf-8")
    headers = (
        {"Content-Disposition": f'attachment; filename="report_{analysis_id}.html"'}
        if download
        else {}
    )
    return HTMLResponse(content=content, headers=headers)


@router.get("/analyses/{analysis_id}/report/assets/{filename}")
def get_report_asset(
    analysis_id: str,
    filename: str,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve screenshot assets referenced by a generated HTML report."""
    asset_path = ReportManager(settings=settings).get_asset_path(analysis_id, filename)
    return FileResponse(path=str(asset_path))
