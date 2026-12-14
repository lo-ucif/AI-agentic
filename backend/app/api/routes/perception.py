"""Phase 06 API routes for the Interface Perception Agent."""

from fastapi import APIRouter, Body, Depends

from app.core.config import Settings, get_settings
from app.schemas.perception import (
    PerceptionAnalyzeRequest,
    PerceptionResult,
    PerceptionStatusResponse,
)
from app.services.perception_service import PerceptionService

router = APIRouter(tags=["Agents - Perception"])


def get_perception_service_with_settings(
    settings: Settings = Depends(get_settings),
) -> PerceptionService:
    """FastAPI dependency returning a PerceptionService bound to active Settings."""
    return PerceptionService(settings=settings)


@router.get("/agents/perception/status", response_model=PerceptionStatusResponse)
def get_perception_status(
    service: PerceptionService = Depends(get_perception_service_with_settings),
) -> PerceptionStatusResponse:
    """Report Perception Agent readiness (prompt, LLM, vision capability, and OCR)."""
    return service.get_status()


@router.post("/agents/perception/{image_id}/analyze", response_model=PerceptionResult)
def analyze_with_perception_agent(
    image_id: str,
    payload: PerceptionAnalyzeRequest | None = Body(default=None),
    service: PerceptionService = Depends(get_perception_service_with_settings),
) -> PerceptionResult:
    """Execute the Interface Perception Agent on an uploaded screenshot and its OCR results."""
    opts = payload or PerceptionAnalyzeRequest()
    return service.analyze_image(
        image_id,
        use_vision=opts.use_vision,
        model=opts.model,
    )


@router.get("/agents/perception/{image_id}/results", response_model=PerceptionResult)
def get_perception_results(
    image_id: str,
    service: PerceptionService = Depends(get_perception_service_with_settings),
) -> PerceptionResult:
    """Retrieve previously generated Perception Agent results for an image."""
    return service.get_results(image_id)
