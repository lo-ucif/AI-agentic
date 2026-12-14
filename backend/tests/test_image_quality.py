"""Unit tests for brightness, contrast, blur detection, and image quality analysis."""

import cv2
import numpy as np

from app.vision.image_preprocessor import analyze_brightness, analyze_contrast
from app.vision.image_quality import analyze_image_quality, compute_laplacian_variance


def test_brightness_analysis_levels() -> None:
    """Verify brightness analysis distinguishes dark, normal, and bright images."""
    dark = np.full((60, 60, 3), 20, dtype=np.uint8)
    normal = np.full((60, 60, 3), 128, dtype=np.uint8)
    bright = np.full((60, 60, 3), 240, dtype=np.uint8)

    assert analyze_brightness(dark)["level"] == "dark"
    assert analyze_brightness(normal)["level"] == "normal"
    assert analyze_brightness(bright)["level"] == "bright"


def test_contrast_analysis_levels() -> None:
    """Verify contrast analysis detects low vs high contrast."""
    flat = np.full((60, 60), 120, dtype=np.uint8)
    checker = np.zeros((60, 60), dtype=np.uint8)
    checker[::2, ::2] = 255
    checker[1::2, 1::2] = 255

    flat_metrics = analyze_contrast(flat)
    high_metrics = analyze_contrast(checker)

    assert flat_metrics["level"] == "low"
    assert flat_metrics["std_dev"] == 0.0
    assert high_metrics["level"] == "high"
    assert high_metrics["dynamic_range"] == 255


def test_blur_detection_laplacian_variance() -> None:
    """Verify sharp edges yield significantly higher Laplacian variance than blurred images."""
    sharp = np.zeros((200, 200), dtype=np.uint8)
    cv2.rectangle(sharp, (30, 30), (170, 170), 255, 3)
    cv2.putText(sharp, "LOGIN", (45, 115), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 2)

    blurred = cv2.GaussianBlur(sharp, (15, 15), 5.0)

    sharp_var = compute_laplacian_variance(sharp)
    blurred_var = compute_laplacian_variance(blurred)

    assert sharp_var > blurred_var * 3


def test_quality_report_returns_warnings_without_usability_rejection() -> None:
    """Verify full quality analysis emits warnings and non-evaluative disclaimer."""
    small_dark_flat = np.full((120, 160, 3), 15, dtype=np.uint8)
    report = analyze_image_quality(small_dark_flat)

    assert report["dimensions"] == {"width": 160, "height": 120, "aspect_ratio": 1.3333}
    assert report["resolution"]["tier"] == "low"
    assert report["brightness"]["level"] == "dark"
    assert report["contrast"]["level"] == "low"
    assert report["blur"]["indicator"] == "potentially_blurry"
    assert len(report["warnings"]) >= 3
    assert "preliminary" in report["note"].lower()
