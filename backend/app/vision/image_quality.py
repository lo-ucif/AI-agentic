"""Preliminary image quality analysis (non-evaluative technical indicators)."""

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.vision.image_loader import load_image_cv2
from app.vision.image_preprocessor import (
    analyze_brightness,
    analyze_contrast,
    convert_to_grayscale,
)


def compute_laplacian_variance(image: np.ndarray) -> float:
    """Compute Laplacian variance as a preliminary sharpness/blur indicator."""
    gray = convert_to_grayscale(image)
    laplacian = cv2.Laplacian(gray, cv2.CV_64F)
    return float(laplacian.var())


def analyze_image_quality(path_or_array: Path | str | np.ndarray) -> dict[str, Any]:
    """Measure resolution, dimensions, brightness, contrast, and Laplacian blur variance."""
    image = (
        path_or_array
        if isinstance(path_or_array, np.ndarray)
        else load_image_cv2(path_or_array)
    )

    height, width = image.shape[:2]
    total_pixels = int(width * height)
    aspect_ratio = round(width / height, 4)

    if width < 320 or height < 240:
        resolution_tier = "low"
    elif width >= 1280 and height >= 720:
        resolution_tier = "high"
    else:
        resolution_tier = "standard"

    brightness = analyze_brightness(image)
    contrast = analyze_contrast(image)
    laplacian_var = round(compute_laplacian_variance(image), 2)

    if laplacian_var < 50.0:
        blur_indicator = "potentially_blurry"
    elif laplacian_var < 150.0:
        blur_indicator = "moderate_sharpness"
    else:
        blur_indicator = "sharp"

    warnings: list[str] = []
    if resolution_tier == "low":
        warnings.append(
            f"Low image resolution ({width}x{height}); fine UI text or details may be harder to read."
        )
    if brightness["level"] == "dark":
        warnings.append(
            f"Low average brightness ({brightness['mean_brightness']}/255); image may be dark or low-key."
        )
    elif brightness["level"] == "bright":
        warnings.append(
            f"High average brightness ({brightness['mean_brightness']}/255); bright regions may dominate."
        )
    if contrast["level"] == "low":
        warnings.append(
            f"Low overall pixel contrast (std_dev={contrast['std_dev']}); uniform background or low contrast."
        )
    if blur_indicator == "potentially_blurry":
        warnings.append(
            f"Low Laplacian variance ({laplacian_var}); image may contain blur or large smooth regions."
        )

    return {
        "dimensions": {
            "width": int(width),
            "height": int(height),
            "aspect_ratio": aspect_ratio,
        },
        "resolution": {
            "width": int(width),
            "height": int(height),
            "total_pixels": total_pixels,
            "tier": resolution_tier,
        },
        "brightness": brightness,
        "contrast": contrast,
        "blur": {
            "laplacian_variance": laplacian_var,
            "indicator": blur_indicator,
        },
        "warnings": warnings,
        "note": (
            "These measurements are preliminary technical indicators, "
            "not definitive usability or accessibility judgments."
        ),
    }
