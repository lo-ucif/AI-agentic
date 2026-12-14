"""Reusable image metadata extraction utilities."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from app.core.exceptions import CorruptedImageError
from app.vision.image_loader import get_image_channels, load_image_cv2, verify_image_exists


@dataclass(slots=True)
class ImageMetadata:
    """Structured metadata for a stored image."""

    width: int
    height: int
    aspect_ratio: float
    channels: int
    format: str | None
    color_mode: str
    file_size: int

    def to_dict(self) -> dict[str, Any]:
        """Convert metadata to a JSON-serializable dictionary."""
        return asdict(self)


def extract_image_metadata(path: Path | str) -> ImageMetadata:
    """Extract dimensions, aspect ratio, channels, file size, format, and color mode."""
    image_path = verify_image_exists(path)
    cv_image = load_image_cv2(image_path)

    height, width = cv_image.shape[:2]
    channels = get_image_channels(cv_image)
    aspect_ratio = round(width / height, 4)
    file_size = image_path.stat().st_size

    try:
        with Image.open(image_path) as pil_img:
            image_format = pil_img.format
            color_mode = pil_img.mode
    except (UnidentifiedImageError, OSError) as exc:
        raise CorruptedImageError(f"Failed to read metadata for {image_path.name}.") from exc

    return ImageMetadata(
        width=int(width),
        height=int(height),
        aspect_ratio=aspect_ratio,
        channels=channels,
        format=image_format,
        color_mode=color_mode,
        file_size=int(file_size),
    )
