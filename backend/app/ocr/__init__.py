"""Tesseract OCR integration package for Phase 04 text and coordinate extraction."""

from app.ocr.ocr_engine import (
    get_available_languages,
    get_tesseract_version,
    is_tesseract_available,
    resolve_tesseract_cmd,
    run_ocr_data,
    validate_language,
)
from app.ocr.ocr_models import (
    BoundingBox,
    ImageDimensions,
    OCRExtractionRequest,
    OCRExtractionResult,
    OCRStatusResponse,
    OCRTextElement,
    OCRWord,
)
from app.ocr.ocr_service import OCRService, extract_text, get_ocr_service
from app.ocr.text_extractor import extract_words_from_data
from app.ocr.text_processor import normalize_ocr_text, process_extracted_words

__all__ = [
    "BoundingBox",
    "ImageDimensions",
    "OCRExtractionRequest",
    "OCRExtractionResult",
    "OCRService",
    "OCRStatusResponse",
    "OCRTextElement",
    "OCRWord",
    "extract_text",
    "extract_words_from_data",
    "get_available_languages",
    "get_ocr_service",
    "get_tesseract_version",
    "is_tesseract_available",
    "normalize_ocr_text",
    "process_extracted_words",
    "resolve_tesseract_cmd",
    "run_ocr_data",
    "validate_language",
]
