"""OpenCV-based image loading and structural verification utilities."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from app.core.exceptions import CorruptedImageError, ImageLoadError, ImageNotFoundError


@dataclass(slots=True)
class ImageLoadInfo:
    """Summary returned when loading and inspecting an image file."""

    filename: str
    width: int
    height: int
    channels: int
    format: str | None
    is_valid: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Convert to a JSON-serializable dictionary."""
        return asdict(self)


def verify_image_exists(path: Path | str) -> Path:
    """Verify that the target path exists and is a regular file."""
    resolved = Path(path)
    if not resolved.exists() or not resolved.is_file():
        raise ImageNotFoundError(f"Image file not found: {resolved.name}")
    return resolved


def load_image_cv2(path: Path | str) -> np.ndarray:
    """Load an image using OpenCV while preserving original channels."""
    image_path = verify_image_exists(path)

    image = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED)
    if image is None or image.size == 0:
        raise CorruptedImageError(f"Unable to decode image file: {image_path.name}")

    if image.ndim not in (2, 3):
        raise ImageLoadError(f"Unsupported image array dimensionality ({image.ndim}) for {image_path.name}.")

    height, width = image.shape[:2]
    if width <= 0 or height <= 0:
        raise CorruptedImageError(f"Decoded image has invalid dimensions: {width}x{height}.")

    return image


def get_image_channels(image: np.ndarray) -> int:
    """Return channel count from an OpenCV numpy image array."""
    if image.ndim == 2:
        return 1
    if image.ndim == 3:
        return int(image.shape[2])
    raise ImageLoadError(f"Unsupported image array dimensionality: {image.ndim}")


def detect_image_format(path: Path | str) -> str | None:
    """Identify image format (e.g., PNG, JPEG, WEBP) via Pillow header inspection."""
    image_path = verify_image_exists(path)
    try:
        with Image.open(image_path) as img:
            return img.format
    except (UnidentifiedImageError, OSError):
        return None


def inspect_image(path: Path | str, display_filename: str | None = None) -> ImageLoadInfo:
    """Load an image with OpenCV and return verified dimensions, channels, and format."""
    image_path = verify_image_exists(path)
    image = load_image_cv2(image_path)
    height, width = image.shape[:2]
    channels = get_image_channels(image)
    fmt = detect_image_format(image_path)

    return ImageLoadInfo(
        filename=display_filename or image_path.name,
        width=int(width),
        height=int(height),
        channels=channels,
        format=fmt,
        is_valid=True,
    )
