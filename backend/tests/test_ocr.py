"""Unit and API integration tests for Phase 04 Tesseract OCR integration."""

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ImageNotFoundError,
    OCRLanguageError,
    TesseractNotInstalledError,
    UnsupportedImageFormatError,
)
from app.main import app
from app.ocr.ocr_engine import is_tesseract_available, validate_language
from app.ocr.ocr_service import extract_text
from app.ocr.text_extractor import extract_words_from_data
from app.ocr.text_processor import process_extracted_words


def _ocr_test_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "upload_dir": str(tmp_path / "uploads"),
        "processed_dir": str(tmp_path / "processed"),
        "annotated_dir": str(tmp_path / "annotated"),
        "ocr_dir": str(tmp_path / "ocr"),
        "ocr_default_language": "eng",
        "ocr_default_psm": 6,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_ui_screenshot(path: Path) -> bytes:
    """Render a clean synthetic UI login screenshot with high-contrast text."""
    img = Image.new("RGB", (900, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=36)

    draw.text((60, 40), "Welcome to our website", fill=(15, 23, 42), font=font)
    draw.rectangle([60, 120, 280, 195], fill=(235, 242, 252))
    draw.text((85, 135), "Login", fill=(15, 23, 42), font=font)
    draw.text((60, 230), "Email", fill=(15, 23, 42), font=font)
    draw.text((60, 300), "Password", fill=(15, 23, 42), font=font)

    img.save(path, format="PNG")
    return path.read_bytes()


def test_tesseract_availability() -> None:
    """1. Verify Tesseract OCR is installed and detected in this environment."""
    assert is_tesseract_available() is True


def test_extract_text_from_valid_ui_screenshot(tmp_path: Path) -> None:
    """2 & 7. Verify OCR extracts visible UI text and valid bounding boxes."""
    img_path = tmp_path / "login_ui.png"
    _create_ui_screenshot(img_path)

    cfg = _ocr_test_settings(tmp_path)
    result = extract_text(img_path, language="eng", settings=cfg)

    assert result.status == "success"
    assert result.image_dimensions.width == 900
    assert result.image_dimensions.height == 420
    assert result.language == "eng"
    assert result.total_detected_words >= 4

    lowered = result.full_text.lower()
    assert "login" in lowered
    assert "email" in lowered
    assert "password" in lowered

    assert len(result.detected_elements) >= 3
    for element in result.detected_elements:
        assert element.text.strip() != ""
        assert 0.0 <= element.confidence <= 100.0
        assert 0 <= element.bounding_box.x < 900
        assert 0 <= element.bounding_box.y < 420
        assert element.bounding_box.x + element.bounding_box.width <= 900
        assert element.bounding_box.y + element.bounding_box.height <= 420


def test_extract_text_from_blank_image_without_text(tmp_path: Path) -> None:
    """3. Verify blank image without readable text succeeds with zero words."""
    blank_path = tmp_path / "blank.png"
    Image.new("RGB", (400, 300), color=(245, 245, 245)).save(blank_path, format="PNG")

    cfg = _ocr_test_settings(tmp_path)
    result = extract_text(blank_path, language="eng", settings=cfg)

    assert result.status == "success"
    assert result.total_detected_words == 0
    assert result.full_text == ""
    assert result.detected_elements == []


def test_extract_text_invalid_image_path_raises(tmp_path: Path) -> None:
    """4. Verify nonexistent image path raises ImageNotFoundError."""
    missing = tmp_path / "does_not_exist.png"
    with pytest.raises(ImageNotFoundError):
        extract_text(missing, language="eng", settings=_ocr_test_settings(tmp_path))


def test_extract_text_unsupported_image_format_raises(tmp_path: Path) -> None:
    """5. Verify unsupported format (BMP) raises UnsupportedImageFormatError."""
    bmp_path = tmp_path / "unsupported.bmp"
    Image.new("RGB", (200, 100), color=(255, 255, 255)).save(bmp_path, format="BMP")

    with pytest.raises(UnsupportedImageFormatError):
        extract_text(bmp_path, language="eng", settings=_ocr_test_settings(tmp_path))


def test_confidence_and_coordinate_filtering() -> None:
    """6 & 7. Verify invalid confidences, empty text, and out-of-bounds boxes are handled cleanly."""
    raw_data = {
        "text": ["", "   ", "Login", "Broken", "Submit"],
        "conf": ["-1", "95", "95.6", "-5", "88.4"],
        "left": [0, 10, 120, 50, 195],
        "top": [0, 10, 80, 50, 80],
        "width": [200, 50, 80, 40, 60],
        "height": [200, 20, 35, 20, 35],
        "page_num": [1, 1, 1, 1, 1],
        "block_num": [1, 1, 1, 1, 1],
        "par_num": [1, 1, 1, 1, 1],
        "line_num": [1, 1, 1, 1, 1],
        "word_num": [0, 1, 2, 3, 4],
    }

    words = extract_words_from_data(raw_data, image_width=220, image_height=200)
    assert len(words) == 2
    assert words[0].text == "Login"
    assert words[0].confidence == 95.6
    assert words[1].text == "Submit"
    # Clamped to image_width=220 -> 220 - 195 = 25
    assert words[1].bounding_box.width == 25

    elements, _, full_text = process_extracted_words(words)
    assert full_text == "Login Submit"
    assert len(elements) == 1
    assert elements[0].confidence == pytest.approx(92.0)
    assert len(elements[0].words) == 2


def test_english_and_french_language_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """8. Verify English and French language configuration and validation."""
    monkeypatch.setenv("OCR_DEFAULT_LANGUAGE", "eng+fra")
    monkeypatch.setenv("OCR_DEFAULT_PSM", "6")
    get_settings.cache_clear()
    cfg = get_settings()

    assert cfg.ocr_default_language == "eng+fra"
    assert cfg.ocr_default_psm == 6
    assert validate_language("eng+fra", ["eng", "fra", "osd"]) == "eng+fra"

    with pytest.raises(OCRLanguageError) as exc_info:
        validate_language("eng+fra", ["eng", "osd"])
    assert "fra" in exc_info.value.message

    get_settings.cache_clear()


def test_ocr_api_status_extract_and_results_endpoints(tmp_path: Path) -> None:
    """9. Verify GET /ocr/status, POST /ocr/{id}/extract, and GET /ocr/{id}/results."""
    cfg = _ocr_test_settings(tmp_path)
    img_path = tmp_path / "sample.png"
    img_bytes = _create_ui_screenshot(img_path)

    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)

        status_resp = client.get("/api/v1/ocr/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["available"] is True
        assert status_data["tesseract_installed"] is True
        assert "eng" in status_data["supported_languages"]

        upload_resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("login.png", img_bytes, "image/png")},
        )
        assert upload_resp.status_code == 200
        image_id = upload_resp.json()["image"]["image_id"]

        # Preprocess with grayscale (keeps original dimensions and preserves original file)
        prep_resp = client.post(
            f"/api/v1/images/{image_id}/preprocess",
            json={"operations": ["grayscale"]},
        )
        assert prep_resp.status_code == 200

        extract_resp = client.post(
            f"/api/v1/ocr/{image_id}/extract",
            json={"language": "eng", "psm": 6, "use_processed": True},
        )
        assert extract_resp.status_code == 200
        extracted = extract_resp.json()
        assert extracted["image_id"] == image_id
        assert extracted["status"] == "success"
        assert extracted["source_variant"] == "processed"
        assert extracted["image_dimensions"] == {"width": 900, "height": 420}
        assert "login" in extracted["full_text"].lower()
        assert extracted["total_detected_words"] >= 4
        assert len(extracted["detected_elements"]) >= 3

        saved_resp = client.get(f"/api/v1/ocr/{image_id}/results")
        assert saved_resp.status_code == 200
        assert saved_resp.json()["full_text"] == extracted["full_text"]

        missing_resp = client.get("/api/v1/ocr/nonexistent123/results")
        assert missing_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_missing_tesseract_error_handling(tmp_path: Path) -> None:
    """10. Verify graceful status and 503 error handling when Tesseract is missing."""
    cfg = _ocr_test_settings(tmp_path, tesseract_cmd=str(tmp_path / "missing_tesseract.exe"))
    img_path = tmp_path / "ui.png"
    img_bytes = _create_ui_screenshot(img_path)

    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)

        status_resp = client.get("/api/v1/ocr/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["available"] is False
        assert status_resp.json()["tesseract_installed"] is False

        upload_resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("ui.png", img_bytes, "image/png")},
        )
        image_id = upload_resp.json()["image"]["image_id"]

        extract_resp = client.post(f"/api/v1/ocr/{image_id}/extract")
        assert extract_resp.status_code == 503
        assert extract_resp.json()["error"] == "tesseract_not_installed"
    finally:
        app.dependency_overrides.clear()

    # Also verify shutil.which returning None is handled cleanly
    cfg_path = _ocr_test_settings(tmp_path, tesseract_cmd="")
    with patch("app.ocr.ocr_engine.shutil.which", return_value=None):
        assert is_tesseract_available(cfg_path) is False
        with pytest.raises(TesseractNotInstalledError):
            extract_text(img_path, language="eng", settings=cfg_path)
