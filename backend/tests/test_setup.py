"""Phase 01 setup verification tests."""

import importlib
from pathlib import Path
import sys

import cv2
from fastapi.testclient import TestClient
from PIL import Image
from playwright.sync_api import sync_playwright
import pytest

from app.main import app


def test_python_version() -> None:
    """Verify Python 3.11+ is active."""
    assert sys.version_info >= (3, 11)


@pytest.mark.parametrize(
    "module_name",
    [
        "cv2",
        "PIL",
        "pytesseract",
        "playwright",
        "langgraph",
        "fastapi",
        "uvicorn",
        "python_multipart",
        "dotenv",
        "pydantic",
        "pytest",
    ],
)
def test_required_packages_importable(module_name: str) -> None:
    """Verify all required Phase 01 packages can be imported."""
    module = importlib.import_module(module_name)
    assert module is not None


def test_opencv_and_pillow_load_image(tmp_path: Path) -> None:
    """Verify Pillow can save/open an image and OpenCV can load it."""
    image_path = tmp_path / "setup_check.png"
    created = Image.new("RGB", (64, 48), color=(12, 34, 56))
    created.save(image_path)

    with Image.open(image_path) as pil_img:
        assert pil_img.size == (64, 48)
        assert pil_img.mode == "RGB"

    cv_img = cv2.imread(str(image_path))
    assert cv_img is not None
    assert cv_img.shape == (48, 64, 3)


def test_health_endpoint() -> None:
    """Verify the FastAPI /health endpoint returns expected Phase 01 JSON."""
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "project": "Usability Evaluator",
        "phase": "01",
    }


def test_playwright_launches_browser() -> None:
    """Verify Playwright can launch and close headless Chromium."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        assert browser.is_connected()
        browser.close()
