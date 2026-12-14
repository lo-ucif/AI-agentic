"""Unit tests for OpenCV-based image loading and inspection."""

from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from app.core.exceptions import CorruptedImageError, ImageNotFoundError
from app.vision.image_loader import inspect_image, load_image_cv2, verify_image_exists


def test_load_and_inspect_rgb_png(tmp_path: Path) -> None:
    """Verify loading and inspecting a valid RGB PNG image."""
    img_path = tmp_path / "login-page.png"
    Image.new("RGB", (150, 100), color=(40, 90, 180)).save(img_path, format="PNG")

    arr = load_image_cv2(img_path)
    assert isinstance(arr, np.ndarray)
    assert arr.shape == (100, 150, 3)

    info = inspect_image(img_path)
    assert info.to_dict() == {
        "filename": "login-page.png",
        "width": 150,
        "height": 100,
        "channels": 3,
        "format": "PNG",
        "is_valid": True,
    }


def test_load_rgba_and_grayscale_channels(tmp_path: Path) -> None:
    """Verify channel extraction for RGBA (4) and Grayscale (1) images."""
    rgba_path = tmp_path / "overlay.png"
    gray_path = tmp_path / "gray.png"

    Image.new("RGBA", (80, 60), color=(10, 20, 30, 128)).save(rgba_path, format="PNG")
    Image.new("L", (80, 60), color=140).save(gray_path, format="PNG")

    rgba_info = inspect_image(rgba_path)
    gray_info = inspect_image(gray_path)

    assert rgba_info.channels == 4
    assert gray_info.channels == 1


def test_load_missing_image_raises(tmp_path: Path) -> None:
    """Verify missing image path raises ImageNotFoundError."""
    missing = tmp_path / "does_not_exist.png"
    with pytest.raises(ImageNotFoundError):
        verify_image_exists(missing)
    with pytest.raises(ImageNotFoundError):
        load_image_cv2(missing)


def test_load_corrupted_image_raises(tmp_path: Path) -> None:
    """Verify corrupted image bytes fail OpenCV decoding cleanly."""
    bad_path = tmp_path / "broken.png"
    bad_path.write_bytes(b"corrupted-not-an-image")

    with pytest.raises(CorruptedImageError):
        load_image_cv2(bad_path)
