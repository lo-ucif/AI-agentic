"""Tesseract OCR initialization, language verification, and data extraction engine."""

from collections.abc import Sequence
from pathlib import Path
import re
import shutil
from typing import Any

import cv2
import numpy as np
import pytesseract
from pytesseract import Output, TesseractError, TesseractNotFoundError

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    OCRExecutionError,
    OCRLanguageError,
    TesseractNotInstalledError,
)

_LANG_TOKEN_RE = re.compile(r"^[A-Za-z0-9_]+$")


def resolve_tesseract_cmd(settings: Settings | None = None) -> str:
    """Resolve the Tesseract executable path from TESSERACT_CMD or system PATH."""
    cfg = settings or get_settings()
    configured = cfg.tesseract_cmd.strip()

    if configured:
        candidate_path = Path(configured)
        if candidate_path.is_file():
            resolved = str(candidate_path.resolve())
        else:
            which_path = shutil.which(configured)
            if not which_path:
                raise TesseractNotInstalledError(
                    f"Configured TESSERACT_CMD executable was not found: '{configured}'."
                )
            resolved = which_path
    else:
        which_path = shutil.which("tesseract")
        if not which_path:
            raise TesseractNotInstalledError(
                "Tesseract OCR executable was not found on PATH. "
                "Install Tesseract OCR and/or configure TESSERACT_CMD in backend/.env."
            )
        resolved = which_path

    pytesseract.pytesseract.tesseract_cmd = resolved
    return resolved


def is_tesseract_available(settings: Settings | None = None) -> bool:
    """Return True when Tesseract is reachable and responds with a version."""
    try:
        resolve_tesseract_cmd(settings)
        pytesseract.get_tesseract_version()
        return True
    except (TesseractNotInstalledError, TesseractNotFoundError, TesseractError, OSError):
        return False


def get_tesseract_version(settings: Settings | None = None) -> str | None:
    """Return installed Tesseract version string, or None if unavailable."""
    try:
        resolve_tesseract_cmd(settings)
        return str(pytesseract.get_tesseract_version())
    except (TesseractNotInstalledError, TesseractNotFoundError, TesseractError, OSError):
        return None


def get_available_languages(settings: Settings | None = None) -> list[str]:
    """Return sorted list of installed Tesseract language packs (tessdata)."""
    resolve_tesseract_cmd(settings)
    try:
        langs = pytesseract.get_languages(config="")
        return sorted({lang.strip() for lang in langs if lang and lang.strip()})
    except TesseractNotFoundError as exc:
        raise TesseractNotInstalledError() from exc
    except TesseractError as exc:
        raise OCRExecutionError(f"Failed to query Tesseract languages: {exc}") from exc


def parse_language_codes(language: str) -> list[str]:
    """Split and validate '+'-delimited Tesseract language codes."""
    parts = [part.strip() for part in language.split("+") if part.strip()]
    if not parts:
        raise OCRLanguageError("OCR language specification must not be empty.")

    for code in parts:
        if not _LANG_TOKEN_RE.match(code):
            raise OCRLanguageError(
                f"Invalid OCR language code '{code}'. Use alphanumeric codes like 'eng' or 'eng+fra'."
            )
    return parts


def validate_language(
    language: str,
    available_languages: Sequence[str] | None = None,
) -> str:
    """Validate requested OCR language codes against installed Tesseract languages."""
    parts = parse_language_codes(language)
    normalized = "+".join(parts)

    if available_languages is not None:
        available_set = set(available_languages)
        missing = [code for code in parts if code not in available_set]
        if missing:
            installed_display = ", ".join(sorted(available_set)) or "none"
            raise OCRLanguageError(
                f"OCR language pack(s) not installed: {', '.join(missing)}. "
                f"Available languages: {installed_display}. "
                "Install the missing .traineddata file(s) into Tesseract's tessdata directory."
            )

    return normalized


def _prepare_image_for_tesseract(image: np.ndarray) -> np.ndarray:
    """Convert OpenCV BGR/BGRA image arrays to RGB or grayscale for pytesseract."""
    if image.ndim == 2:
        return image
    if image.ndim == 3:
        channels = image.shape[2]
        if channels == 1:
            return image[:, :, 0]
        if channels == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        if channels == 4:
            return cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
    raise OCRExecutionError("Unsupported image dimensions for OCR processing.")


def run_ocr_data(
    image: np.ndarray,
    *,
    language: str | None = None,
    psm: int | None = None,
    settings: Settings | None = None,
) -> tuple[dict[str, list[Any]], str, int]:
    """Execute pytesseract.image_to_data and return (raw_data_dict, language, psm)."""
    cfg = settings or get_settings()
    resolve_tesseract_cmd(cfg)

    target_language = (language or cfg.ocr_default_language).strip()
    target_psm = cfg.ocr_default_psm if psm is None else psm
    if not 0 <= target_psm <= 13:
        raise OCRExecutionError(f"Invalid Tesseract PSM value {target_psm}; expected 0..13.")

    available_langs = get_available_languages(cfg)
    validated_lang = validate_language(target_language, available_langs)
    prepared = _prepare_image_for_tesseract(image)

    try:
        data = pytesseract.image_to_data(
            prepared,
            lang=validated_lang,
            config=f"--psm {target_psm}",
            output_type=Output.DICT,
        )
    except TesseractNotFoundError as exc:
        raise TesseractNotInstalledError() from exc
    except TesseractError as exc:
        msg = str(exc)
        if "failed loading language" in msg.lower() or "traineddata" in msg.lower():
            raise OCRLanguageError(f"Tesseract failed to load language '{validated_lang}': {msg}") from exc
        raise OCRExecutionError(f"Tesseract OCR execution failed: {msg}") from exc

    return data, validated_lang, target_psm
