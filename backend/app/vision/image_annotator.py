"""Manual screenshot annotation utilities (bounding boxes, rectangles, and labels)."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.core.exceptions import ImageOperationError


@dataclass(slots=True)
class BoundingBox:
    """Caller-supplied bounding box definition for screenshot annotation."""

    x: int
    y: int
    width: int
    height: int
    label: str | None = None
    color: tuple[int, int, int] = (0, 200, 0)
    thickness: int = 2


def _ensure_drawable_bgr(image: np.ndarray) -> np.ndarray:
    """Return a writable 3-channel BGR copy for colored OpenCV annotations."""
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    if image.ndim == 3 and image.shape[2] == 3:
        return image.copy()
    raise ImageOperationError("Unsupported image array shape for annotation.")


def draw_rectangle(
    image: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    *,
    color: tuple[int, int, int] = (0, 200, 0),
    thickness: int = 2,
) -> np.ndarray:
    """Draw a rectangle from (x1, y1) to (x2, y2) on a copy of the image."""
    if x2 <= x1 or y2 <= y1:
        raise ImageOperationError("Rectangle coordinates must satisfy x2 > x1 and y2 > y1.")
    if thickness <= 0:
        raise ImageOperationError("Rectangle thickness must be greater than 0.")

    canvas = _ensure_drawable_bgr(image)
    cv2.rectangle(canvas, (x1, y1), (x2, y2), color, thickness)
    return canvas


def add_label(
    image: np.ndarray,
    text: str,
    x: int,
    y: int,
    *,
    bg_color: tuple[int, int, int] = (0, 200, 0),
    text_color: tuple[int, int, int] = (0, 0, 0),
    font_scale: float = 0.5,
    thickness: int = 1,
) -> np.ndarray:
    """Draw a readable text label with a solid background box on a copy of the image."""
    if not text or not text.strip():
        raise ImageOperationError("Annotation label text must not be empty.")

    canvas = _ensure_drawable_bgr(image)
    img_h, img_w = canvas.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    (text_w, text_h), baseline = cv2.getTextSize(text, font, font_scale, thickness)
    pad = 4

    box_x1 = max(0, min(x, max(0, img_w - text_w - 2 * pad)))
    # Place above y when there is room, otherwise directly inside/below y.
    if y - text_h - 2 * pad >= 0:
        box_y1 = y - text_h - 2 * pad
        box_y2 = y
    else:
        box_y1 = max(0, min(y, max(0, img_h - text_h - 2 * pad)))
        box_y2 = min(img_h - 1, box_y1 + text_h + 2 * pad)

    box_x2 = min(img_w - 1, box_x1 + text_w + 2 * pad)
    cv2.rectangle(canvas, (box_x1, box_y1), (box_x2, box_y2), bg_color, cv2.FILLED)

    text_origin = (box_x1 + pad, max(text_h, box_y2 - baseline - pad // 2))
    cv2.putText(canvas, text, text_origin, font, font_scale, text_color, thickness, cv2.LINE_AA)
    return canvas


def draw_bounding_box(
    image: np.ndarray,
    x: int,
    y: int,
    width: int,
    height: int,
    *,
    label: str | None = None,
    color: tuple[int, int, int] = (0, 200, 0),
    thickness: int = 2,
) -> np.ndarray:
    """Draw a bounding box (x, y, width, height) with an optional label on an image copy."""
    if width <= 0 or height <= 0:
        raise ImageOperationError("Bounding box width and height must be greater than 0.")

    canvas = draw_rectangle(
        image,
        x,
        y,
        x + width,
        y + height,
        color=color,
        thickness=thickness,
    )
    if label:
        canvas = add_label(canvas, label, x, y, bg_color=color)
    return canvas


def annotate_image(image: np.ndarray, boxes: Sequence[BoundingBox]) -> np.ndarray:
    """Draw multiple caller-provided bounding boxes onto a copy of the image."""
    canvas = _ensure_drawable_bgr(image)
    for box in boxes:
        canvas = draw_bounding_box(
            canvas,
            box.x,
            box.y,
            box.width,
            box.height,
            label=box.label,
            color=box.color,
            thickness=box.thickness,
        )
    return canvas


def save_annotated_image(image: np.ndarray, output_path: Path | str) -> Path:
    """Save an annotated image array to disk as PNG/image without modifying any source file."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(target), image):
        raise ImageOperationError(f"Failed to save annotated image to {target.name}.")
    return target
