"""Phase 04 API routes for Tesseract OCR status, extraction, and saved results."""

from fastapi import APIRouter, Body, Depends

from app.core.config import Settings, get_settings
from app.ocr.ocr_models import (
    OCRExtractionRequest,
    OCRExtractionResult,
    OCRStatusResponse,
)
from app.ocr.ocr_service import OCRService

router = APIRouter(tags=["OCR"])


def get_ocr_service_with_settings(settings: Settings = Depends(get_settings)) -> OCRService:
    """Dependency constructing OCRService with injected Settings (test-override friendly)."""
    return OCRService(settings=settings)


@router.get("/ocr/status", response_model=OCRStatusResponse)
def get_ocr_status(
    service: OCRService = Depends(get_ocr_service_with_settings),
) -> OCRStatusResponse:
    """Check Tesseract installation status, version, and available languages."""
    return service.get_status()


@router.post("/ocr/{image_id}/extract", response_model=OCRExtractionResult)
def extract_ocr_text(
    image_id: str,
    payload: OCRExtractionRequest | None = Body(default=None),
    service: OCRService = Depends(get_ocr_service_with_settings),
) -> OCRExtractionResult:
    """Run Tesseract OCR on a stored screenshot and return structured text with bounding boxes."""
    opts = payload or OCRExtractionRequest()
    return service.extract_for_image_id(
        image_id,
        language=opts.language,
        psm=opts.psm,
        use_processed=opts.use_processed,
    )


@router.get("/ocr/{image_id}/results", response_model=OCRExtractionResult)
def get_ocr_results(
    image_id: str,
    service: OCRService = Depends(get_ocr_service_with_settings),
) -> OCRExtractionResult:
    """Retrieve previously extracted OCR results for an uploaded image."""
    return service.get_results(image_id)
