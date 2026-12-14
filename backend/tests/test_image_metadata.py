"""Unit tests for image metadata extraction across RGB, RGBA, and Grayscale modes."""

from pathlib import Path

from PIL import Image

from app.vision.image_metadata import extract_image_metadata


def test_metadata_extraction_rgb(tmp_path: Path) -> None:
    """Verify metadata extraction for an RGB PNG image."""
    path = tmp_path / "rgb.png"
    Image.new("RGB", (300, 200), color=(25, 50, 75)).save(path, format="PNG")

    meta = extract_image_metadata(path).to_dict()
    assert meta["width"] == 300
    assert meta["height"] == 200
    assert meta["aspect_ratio"] == 1.5
    assert meta["channels"] == 3
    assert meta["format"] == "PNG"
    assert meta["color_mode"] == "RGB"
    assert meta["file_size"] == path.stat().st_size


def test_metadata_extraction_rgba(tmp_path: Path) -> None:
    """Verify metadata extraction for an RGBA image with alpha channel."""
    path = tmp_path / "rgba.png"
    Image.new("RGBA", (160, 80), color=(255, 0, 0, 128)).save(path, format="PNG")

    meta = extract_image_metadata(path).to_dict()
    assert meta["width"] == 160
    assert meta["height"] == 80
    assert meta["aspect_ratio"] == 2.0
    assert meta["channels"] == 4
    assert meta["color_mode"] == "RGBA"


def test_metadata_extraction_grayscale(tmp_path: Path) -> None:
    """Verify metadata extraction for a single-channel grayscale image."""
    path = tmp_path / "gray.png"
    Image.new("L", (100, 100), color=200).save(path, format="PNG")

    meta = extract_image_metadata(path).to_dict()
    assert meta["width"] == 100
    assert meta["height"] == 100
    assert meta["aspect_ratio"] == 1.0
    assert meta["channels"] == 1
    assert meta["color_mode"] == "L"
