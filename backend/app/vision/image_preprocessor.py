"""Modular image preprocessing operations that preserve original screenshots."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from app.core.exceptions import ImageOperationError
from app.vision.image_loader import get_image_channels, load_image_cv2
from app.vision.image_validator import safe_resolve_storage_path

SUPPORTED_PREPROCESS_OPERATIONS = frozenset(
    {"resize", "grayscale", "normalize", "crop", "color_space"}
)


@dataclass(slots=True)
class PreprocessResult:
    """Summary of an executed preprocessing pipeline run."""

    image_id: str
    processed_id: str
    processed_filename: str
    processed_path: Path
    operations_applied: list[str]
    width: int
    height: int
    channels: int
    format: str = "PNG"

    def to_dict(self) -> dict[str, Any]:
        """Convert to a JSON-serializable summary (excluding absolute disk path)."""
        return {
            "image_id": self.image_id,
            "processed_id": self.processed_id,
            "filename": self.processed_filename,
            "storage_ref": f"processed/{self.processed_filename}",
            "operations_applied": self.operations_applied,
            "width": self.width,
            "height": self.height,
            "channels": self.channels,
            "format": self.format,
        }


def _to_bgr_for_colorspace(image: np.ndarray) -> np.ndarray:
    """Normalize 2D gray or 4-channel BGRA arrays to 3-channel BGR when needed."""
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    if image.ndim == 3 and image.shape[2] == 3:
        return image.copy()
    raise ImageOperationError("Unsupported channel configuration for color space conversion.")


def convert_to_grayscale(image: np.ndarray) -> np.ndarray:
    """Convert BGR or BGRA images to 2D grayscale while preserving already-grayscale arrays."""
    if image.ndim == 2:
        return image.copy()
    if image.ndim == 3:
        channels = image.shape[2]
        if channels == 1:
            return image[:, :, 0].copy()
        if channels == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if channels == 4:
            return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    raise ImageOperationError("Unsupported image dimensions for grayscale conversion.")


def resize_image(
    image: np.ndarray,
    *,
    max_width: int | None = None,
    max_height: int | None = None,
    width: int | None = None,
    height: int | None = None,
    upscale: bool = False,
) -> np.ndarray:
    """Resize an image while preserving its original aspect ratio."""
    orig_h, orig_w = image.shape[:2]
    if orig_w <= 0 or orig_h <= 0:
        raise ImageOperationError("Cannot resize an image with invalid dimensions.")

    for label, val in (
        ("max_width", max_width),
        ("max_height", max_height),
        ("width", width),
        ("height", height),
    ):
        if val is not None and val <= 0:
            raise ImageOperationError(f"{label} must be greater than 0.")

    if width is not None or height is not None:
        if width is not None and height is not None:
            scale = min(width / orig_w, height / orig_h)
        elif width is not None:
            scale = width / orig_w
        else:
            scale = height / orig_h  # type: ignore[operator]
    elif max_width is not None or max_height is not None:
        ratios: list[float] = []
        if max_width is not None:
            ratios.append(max_width / orig_w)
        if max_height is not None:
            ratios.append(max_height / orig_h)
        scale = min(ratios)
        if not upscale and scale >= 1.0:
            return image.copy()
    else:
        raise ImageOperationError(
            "Provide max_width, max_height, width, or height for resizing."
        )

    new_w = max(1, int(round(orig_w * scale)))
    new_h = max(1, int(round(orig_h * scale)))

    if new_w == orig_w and new_h == orig_h:
        return image.copy()

    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    return cv2.resize(image, (new_w, new_h), interpolation=interpolation)


def normalize_image(image: np.ndarray) -> np.ndarray:
    """Normalize pixel intensities to the full 0..255 uint8 dynamic range."""
    if image.size == 0:
        raise ImageOperationError("Cannot normalize an empty image.")

    if np.all(image == image.flat[0]):
        return image.astype(np.uint8, copy=True)

    normalized = cv2.normalize(image, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX)
    return normalized.astype(np.uint8)


def analyze_brightness(image: np.ndarray) -> dict[str, Any]:
    """Compute image brightness metrics on a 0..255 luminance scale."""
    gray = convert_to_grayscale(image)
    mean_val = float(np.mean(gray))
    normalized = round(mean_val / 255.0, 4)

    if mean_val < 65.0:
        level = "dark"
    elif mean_val > 200.0:
        level = "bright"
    else:
        level = "normal"

    return {
        "mean_brightness": round(mean_val, 2),
        "normalized_brightness": normalized,
        "level": level,
    }


def analyze_contrast(image: np.ndarray) -> dict[str, Any]:
    """Compute RMS contrast (intensity standard deviation) and dynamic range."""
    gray = convert_to_grayscale(image)
    std_dev = float(np.std(gray))
    min_val = int(np.min(gray))
    max_val = int(np.max(gray))
    dynamic_range = max_val - min_val

    if std_dev < 25.0:
        level = "low"
    elif std_dev > 75.0:
        level = "high"
    else:
        level = "normal"

    return {
        "std_dev": round(std_dev, 2),
        "min_intensity": min_val,
        "max_intensity": max_val,
        "dynamic_range": dynamic_range,
        "level": level,
    }


def convert_color_space(image: np.ndarray, target_space: str) -> np.ndarray:
    """Convert an image array to a target color space (GRAY, RGB, BGR, RGBA, HSV, LAB)."""
    target = target_space.strip().upper()

    if target == "GRAY":
        return convert_to_grayscale(image)
    if target == "BGR":
        return _to_bgr_for_colorspace(image)
    if target == "RGB":
        if image.ndim == 2:
            return cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
        if image.ndim == 3 and image.shape[2] == 4:
            return cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
        if image.ndim == 3 and image.shape[2] == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    if target == "RGBA":
        if image.ndim == 2:
            return cv2.cvtColor(image, cv2.COLOR_GRAY2RGBA)
        if image.ndim == 3 and image.shape[2] == 4:
            return cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA)
        if image.ndim == 3 and image.shape[2] == 3:
            return cv2.cvtColor(image, cv2.COLOR_BGR2RGBA)
    if target == "HSV":
        bgr = _to_bgr_for_colorspace(image)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    if target == "LAB":
        bgr = _to_bgr_for_colorspace(image)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)

    raise ImageOperationError(
        f"Unsupported target color space '{target_space}'. "
        "Supported spaces: GRAY, RGB, BGR, RGBA, HSV, LAB."
    )


def crop_image(
    image: np.ndarray,
    x: int,
    y: int,
    width: int,
    height: int,
) -> np.ndarray:
    """Crop a rectangular region from an image array without mutating the source."""
    img_h, img_w = image.shape[:2]
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise ImageOperationError(
            "Crop coordinates require x >= 0, y >= 0, width > 0, and height > 0."
        )
    if x + width > img_w or y + height > img_h:
        raise ImageOperationError(
            f"Crop region ({x}, {y}, {width}, {height}) exceeds image bounds ({img_w}x{img_h})."
        )
    return image[y : y + height, x : x + width].copy()


def preprocess_image_file(
    source_path: Path,
    output_dir: Path,
    image_id: str,
    operations: Sequence[str],
    *,
    max_width: int | None = None,
    max_height: int | None = None,
    crop_box: tuple[int, int, int, int] | None = None,
    color_space: str | None = None,
) -> PreprocessResult:
    """Apply requested operations to an image file and save the result separately."""
    if not operations:
        raise ImageOperationError("At least one preprocessing operation must be specified.")

    normalized_ops = [op.strip().lower() for op in operations if op.strip()]
    unknown = [op for op in normalized_ops if op not in SUPPORTED_PREPROCESS_OPERATIONS]
    if unknown:
        raise ImageOperationError(
            f"Unsupported operation(s): {', '.join(unknown)}. "
            f"Supported: {', '.join(sorted(SUPPORTED_PREPROCESS_OPERATIONS))}."
        )

    current = load_image_cv2(source_path)

    for op in normalized_ops:
        if op == "grayscale":
            current = convert_to_grayscale(current)
        elif op == "resize":
            current = resize_image(current, max_width=max_width, max_height=max_height)
        elif op == "normalize":
            current = normalize_image(current)
        elif op == "crop":
            if crop_box is None:
                raise ImageOperationError("Operation 'crop' requires crop coordinates (x, y, width, height).")
            current = crop_image(current, *crop_box)
        elif op == "color_space":
            if not color_space:
                raise ImageOperationError("Operation 'color_space' requires a target color_space.")
            current = convert_color_space(current, color_space)

    output_dir.mkdir(parents=True, exist_ok=True)
    processed_id = uuid4().hex
    processed_filename = f"{image_id}_{processed_id}.png"
    output_path = safe_resolve_storage_path(output_dir, processed_filename)

    if not cv2.imwrite(str(output_path), current):
        raise ImageOperationError("Failed to save processed image to storage.")

    height, width = current.shape[:2]
    channels = get_image_channels(current)

    return PreprocessResult(
        image_id=image_id,
        processed_id=processed_id,
        processed_filename=processed_filename,
        processed_path=output_path,
        operations_applied=normalized_ops,
        width=int(width),
        height=int(height),
        channels=channels,
        format="PNG",
    )
