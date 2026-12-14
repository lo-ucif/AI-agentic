"""Aggregated API v1 router combining LLM, image, OCR, and agent endpoints."""

from fastapi import APIRouter

from app.api.routes.images import router as images_router
from app.api.routes.llm import router as llm_router
from app.api.routes.ocr import router as ocr_router
from app.api.routes.perception import router as perception_router

router = APIRouter(prefix="/api/v1")
router.include_router(llm_router)
router.include_router(images_router)
router.include_router(ocr_router)
router.include_router(perception_router)
