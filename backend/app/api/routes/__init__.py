"""Aggregated API v1 router combining LLM, image processing, and OCR endpoints."""

from fastapi import APIRouter

from app.api.routes.images import router as images_router
from app.api.routes.llm import router as llm_router
from app.api.routes.ocr import router as ocr_router

router = APIRouter(prefix="/api/v1")
router.include_router(llm_router)
router.include_router(images_router)
router.include_router(ocr_router)
