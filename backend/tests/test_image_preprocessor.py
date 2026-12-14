"""Unit tests for preprocessing, cropping, annotation, and original image preservation."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image
import pytest

from app.core.exceptions import ImageOperationError
from app.vision.image_annotator import (
    BoundingBox,
    annotate_image,
    draw_bounding_box,
    save_annotated_image,
)
from app.vision.image_preprocessor import (
    convert_color_space,
    convert_to_grayscale,
    crop_image,
    normalize_image,
    preprocess_image_file,
    resize_image,
)


def test_resize_preserves_aspect_ratio() -> None:
    """Verify resizing scales proportionally and does not upscale by default."""
    img = np.zeros((1000, 2000, 3), dtype=np.uint8)

    downscaled = resize_image(img, max_width=1000)
    assert downscaled.shape == (500, 1000, 3)

    unchanged = resize_image(img, max_width=3000)
    assert unchanged.shape == (1000, 2000, 3)


def test_grayscale_and_color_space_conversions() -> None:
    """Verify grayscale conversion and color space transforms across modes."""
    bgr = np.full((40, 60, 3), fill_value=(10, 120, 220), dtype=np.uint8)
    bgra = np.full((40, 60, 4), fill_value=(10, 120, 220, 255), dtype=np.uint8)

    gray_from_bgr = convert_to_grayscale(bgr)
    gray_from_bgra = convert_to_grayscale(bgra)
    assert gray_from_bgr.ndim == 2
    assert gray_from_bgra.ndim == 2

    rgb = convert_color_space(bgr, "RGB")
    assert tuple(rgb[0, 0]) == (220, 120, 10)

    hsv = convert_color_space(bgr, "HSV")
    assert hsv.shape == (40, 60, 3)

    with pytest.raises(ImageOperationError):
        convert_color_space(bgr, "CMYK")


def test_normalize_image_expands_dynamic_range() -> None:
    """Verify normalization stretches pixel intensities to 0..255."""
    low_range = np.array([[50, 100], [100, 150]], dtype=np.uint8)
    norm = normalize_image(low_range)

    assert norm.dtype == np.uint8
    assert int(norm.min()) == 0
    assert int(norm.max()) == 255


def test_crop_image_and_bounds_check() -> None:
    """Verify cropping returns expected region without mutating source array."""
    img = np.zeros((100, 120, 3), dtype=np.uint8)
    img[20:50, 30:70] = (0, 255, 0)

    cropped = crop_image(img, x=30, y=20, width=40, height=30)
    assert cropped.shape == (30, 40, 3)
    assert np.all(cropped == (0, 255, 0))

    with pytest.raises(ImageOperationError):
        crop_image(img, x=100, y=20, width=40, height=30)


def test_bounding_box_annotation_and_save(tmp_path: Path) -> None:
    """Verify bounding boxes and labels draw onto a copy and save cleanly."""
    base = np.full((200, 300, 3), 255, dtype=np.uint8)
    original_snapshot = base.copy()

    annotated = draw_bounding_box(base, 20, 30, 100, 50, label="Submit")
    assert np.array_equal(base, original_snapshot)
    assert not np.array_equal(annotated, base)

    multi = annotate_image(
        base,
        [
            BoundingBox(x=10, y=20, width=80, height=30, label="Input"),
            BoundingBox(x=100, y=80, width=90, height=40, label="Button"),
        ],
    )
    out_file = save_annotated_image(multi, tmp_path / "annotated.png")
    assert out_file.is_file()
    reloaded = cv2.imread(str(out_file))
    assert reloaded is not None
    assert reloaded.shape == (200, 300, 3)


def test_preprocess_file_preserves_original_image(tmp_path: Path) -> None:
    """Verify file preprocessing saves a separate file and leaves original untouched."""
    uploads = tmp_path / "uploads"
    processed = tmp_path / "processed"
    uploads.mkdir()
    src = uploads / "abc12345.png"

    Image.new("RGB", (600, 300), color=(30, 140, 210)).save(src, format="PNG")
    original_bytes = src.read_bytes()

    result = preprocess_image_file(
        source_path=src,
        output_dir=processed,
        image_id="abc12345",
        operations=["grayscale", "resize"],
        max_width=300,
    )

    assert src.read_bytes() == original_bytes
    assert result.processed_path.is_file()
    assert result.processed_path.parent == processed.resolve()
    assert result.width == 300
    assert result.height == 150
    assert result.channels == 1
