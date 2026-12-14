"""High-level OCR orchestration service for direct paths and stored image IDs."""

from pathlib import Path
import time

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    CorruptedImageError,
    ImageNotFoundError,
    OCRExecutionError,
    OCRResultNotFoundError,
    UnsupportedImageFormatError,
)
from app.ocr.ocr_engine import (
    get_available_languages,
    get_tesseract_version,
    parse_language_codes,
    resolve_tesseract_cmd,
    run_ocr_data,
)
from app.ocr.ocr_models import ImageDimensions, OCRExtractionResult, OCRStatusResponse
from app.ocr.text_extractor import extract_words_from_data
from app.ocr.text_processor import process_extracted_words
from app.vision.image_loader import detect_image_format, load_image_cv2, verify_image_exists
from app.vision.image_validator import (
    find_processed_image,
    find_uploaded_image,
    normalize_format_name,
    safe_resolve_storage_path,
    validate_safe_id,
)


def _validate_supported_image_file(path: Path, settings: Settings) -> None:
    """Verify the file exists and its detected format is supported before running OCR."""
    verify_image_exists(path)
    detected = detect_image_format(path)
    if not detected:
        raise CorruptedImageError(f"Unable to identify image format for '{path.name}'.")

    allowed = {normalize_format_name(fmt) for fmt in settings.supported_image_formats}
    normalized = normalize_format_name(detected)
    if normalized not in allowed:
        allowed_str = ", ".join(sorted({fmt.upper() for fmt in settings.supported_image_formats}))
        raise UnsupportedImageFormatError(
            f"Unsupported image format '{detected}'. Supported formats: {allowed_str}."
        )


def extract_text(
    image_path: Path | str,
    language: str | None = None,
    psm: int | None = None,
    *,
    settings: Settings | None = None,
    image_id: str = "direct",
    source_variant: str = "original",
) -> OCRExtractionResult:
    """Validate, load, and run Tesseract OCR on an image file without mutating it."""
    cfg = settings or get_settings()
    resolved_path = Path(image_path)
    _validate_supported_image_file(resolved_path, cfg)

    cv_image = load_image_cv2(resolved_path)
    height, width = cv_image.shape[:2]

    started = time.perf_counter()
    raw_data, used_language, used_psm = run_ocr_data(
        cv_image,
        language=language,
        psm=psm,
        settings=cfg,
    )
    words = extract_words_from_data(raw_data, image_width=int(width), image_height=int(height))
    elements, normalized_words, full_text = process_extracted_words(words)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))

    return OCRExtractionResult(
        image_id=image_id,
        status="success",
        source_variant=source_variant,
        image_dimensions=ImageDimensions(width=int(width), height=int(height)),
        language=used_language,
        psm=used_psm,
        total_detected_words=len(normalized_words),
        full_text=full_text,
        detected_elements=elements,
        words=normalized_words,
        processing_time_ms=max(0, elapsed_ms),
    )


class OCRService:
    """Reusable service for OCR extraction, persistence, and Tesseract diagnostics."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    def get_status(self) -> OCRStatusResponse:
        """Inspect Tesseract installation, version, and available/missing languages."""
        configured_lang = self._settings.ocr_default_language
        default_psm = self._settings.ocr_default_psm

        try:
            resolved_cmd = resolve_tesseract_cmd(self._settings)
        except Exception as exc:
            return OCRStatusResponse(
                available=False,
                tesseract_installed=False,
                version=None,
                tesseract_cmd=None,
                configured_language=configured_lang,
                default_psm=default_psm,
                supported_languages=[],
                missing_configured_languages=[],
                message=str(getattr(exc, "message", exc)),
            )

        version = get_tesseract_version(self._settings)
        if version is None:
            return OCRStatusResponse(
                available=False,
                tesseract_installed=False,
                version=None,
                tesseract_cmd=resolved_cmd,
                configured_language=configured_lang,
                default_psm=default_psm,
                supported_languages=[],
                missing_configured_languages=[],
                message="Tesseract executable found, but version check failed.",
            )

        try:
            langs = get_available_languages(self._settings)
        except OCRExecutionError as exc:
            return OCRStatusResponse(
                available=False,
                tesseract_installed=True,
                version=version,
                tesseract_cmd=resolved_cmd,
                configured_language=configured_lang,
                default_psm=default_psm,
                supported_languages=[],
                missing_configured_languages=[],
                message=exc.message,
            )

        try:
            requested_parts = parse_language_codes(configured_lang)
        except Exception:
            requested_parts = []

        missing_langs = [code for code in requested_parts if code not in set(langs)]
        if missing_langs:
            msg = (
                f"Tesseract is installed (v{version}), but configured language pack(s) "
                f"missing: {', '.join(missing_langs)}."
            )
        else:
            msg = f"Tesseract OCR is ready (v{version})."

        return OCRStatusResponse(
            available=True,
            tesseract_installed=True,
            version=version,
            tesseract_cmd=resolved_cmd,
            configured_language=configured_lang,
            default_psm=default_psm,
            supported_languages=langs,
            missing_configured_languages=missing_langs,
            message=msg,
        )

    def extract_for_image_id(
        self,
        image_id: str,
        *,
        language: str | None = None,
        psm: int | None = None,
        use_processed: bool = True,
    ) -> OCRExtractionResult:
        """Run OCR on a stored image (preferring processed version when available) and save results."""
        safe_id = validate_safe_id(image_id, "image_id")
        original_path, _ = find_uploaded_image(safe_id, settings=self._settings)

        target_path = original_path
        variant = "original"
        if use_processed:
            try:
                target_path = find_processed_image(safe_id, settings=self._settings)
                variant = "processed"
            except ImageNotFoundError:
                target_path = original_path
                variant = "original"

        result = extract_text(
            target_path,
            language=language,
            psm=psm,
            settings=self._settings,
            image_id=safe_id,
            source_variant=variant,
        )

        ocr_dir = self._settings.get_ocr_dir()
        result_path = safe_resolve_storage_path(ocr_dir, f"{safe_id}.ocr.json")
        result_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return result

    def get_results(self, image_id: str) -> OCRExtractionResult:
        """Load previously generated OCR results for image_id."""
        safe_id = validate_safe_id(image_id, "image_id")
        ocr_dir = self._settings.get_ocr_dir()
        result_path = safe_resolve_storage_path(ocr_dir, f"{safe_id}.ocr.json")

        if not result_path.is_file():
            raise OCRResultNotFoundError(
                f"No OCR results found for image '{safe_id}'. Run POST /api/v1/ocr/{safe_id}/extract first."
            )

        try:
            return OCRExtractionResult.model_validate_json(
                result_path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            raise OCRExecutionError(f"Failed to read saved OCR results for '{safe_id}'.") from exc


def get_ocr_service() -> OCRService:
    """FastAPI dependency returning an initialized OCRService."""
    return OCRService()
