"""Unit and API workflow tests for image upload validation and secure storage."""

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.core.config import Settings, get_settings
from app.main import app
from app.vision.image_validator import sanitize_filename


def _make_image_bytes(fmt: str, size: tuple[int, int] = (120, 80), mode: str = "RGB") -> bytes:
    buf = BytesIO()
    Image.new(mode, size, color=(50, 100, 150)).save(buf, format=fmt)
    return buf.getvalue()


def _test_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "upload_dir": str(tmp_path / "uploads"),
        "processed_dir": str(tmp_path / "processed"),
        "annotated_dir": str(tmp_path / "annotated"),
        "max_image_size_mb": 10.0,
        "supported_image_formats": ["PNG", "JPG", "JPEG", "WEBP"],
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.parametrize(
    ("filename", "pil_format", "expected_format"),
    [
        ("screen.png", "PNG", "PNG"),
        ("screen.jpg", "JPEG", "JPEG"),
        ("screen.jpeg", "JPEG", "JPEG"),
        ("screen.webp", "WEBP", "WEBP"),
    ],
)
def test_valid_image_uploads(
    tmp_path: Path,
    filename: str,
    pil_format: str,
    expected_format: str,
) -> None:
    """Verify valid PNG, JPG, JPEG, and WEBP uploads succeed and store securely."""
    cfg = _test_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/images/upload",
            files={"file": (filename, _make_image_bytes(pil_format), "application/octet-stream")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["image"]["filename"] == filename
    assert body["image"]["format"] == expected_format
    assert body["image"]["width"] == 120
    assert body["image"]["height"] == 80
    assert body["image"]["channels"] == 3


def test_invalid_image_extension_rejected(tmp_path: Path) -> None:
    """Verify unsupported extensions such as .txt are rejected with 415."""
    cfg = _test_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("notes.txt", b"hello", "image/png")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 415
    assert resp.json()["error"] == "unsupported_image_format"


def test_corrupted_image_upload_rejected(tmp_path: Path) -> None:
    """Verify corrupted bytes disguised with .png extension are rejected."""
    cfg = _test_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("corrupt.png", b"\x89PNG\r\n\x1a\nbroken", "image/png")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 400
    assert resp.json()["error"] == "corrupted_image"


def test_unsupported_image_format_bmp_rejected(tmp_path: Path) -> None:
    """Verify unsupported binary formats (e.g., BMP even if renamed to .png) are rejected."""
    bmp_bytes = _make_image_bytes("BMP")
    cfg = _test_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        resp_ext = client.post(
            "/api/v1/images/upload",
            files={"file": ("test.bmp", bmp_bytes, "image/bmp")},
        )
        resp_spoofed = client.post(
            "/api/v1/images/upload",
            files={"file": ("spoofed.png", bmp_bytes, "image/png")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp_ext.status_code == 415
    assert resp_spoofed.status_code == 415


def test_empty_image_upload_rejected(tmp_path: Path) -> None:
    """Verify empty image uploads are rejected."""
    cfg = _test_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("empty.png", b"", "image/png")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 400
    assert resp.json()["error"] == "image_validation_error"


def test_oversized_image_upload_rejected(tmp_path: Path) -> None:
    """Verify uploads exceeding MAX_IMAGE_SIZE_MB are rejected with 413."""
    cfg = _test_settings(tmp_path, max_image_size_mb=0.0001)  # ~104 bytes
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("large.png", _make_image_bytes("PNG", size=(400, 400)), "image/png")},
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 413
    assert resp.json()["error"] == "image_too_large"


def test_path_traversal_filename_sanitized_and_preview_blocks_traversal(tmp_path: Path) -> None:
    """Verify unsafe filenames are sanitized and traversal image_id is rejected."""
    assert sanitize_filename("../../etc/passwd.png") == "passwd.png"
    assert sanitize_filename(r"C:\fakepath\my screen.png") == "my_screen.png"

    cfg = _test_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        bad_resp = client.get("/api/v1/images/..%2Fsecret/preview")
    finally:
        app.dependency_overrides.clear()

    assert bad_resp.status_code in (400, 404)


def test_complete_image_processing_api_workflow(tmp_path: Path) -> None:
    """End-to-end API test: upload -> metadata -> quality -> preprocess -> preview."""
    cfg = _test_settings(tmp_path)
    png_bytes = _make_image_bytes("PNG", size=(400, 200), mode="RGB")

    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)

        upload_resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("dashboard.png", png_bytes, "image/png")},
        )
        assert upload_resp.status_code == 200
        image_id = upload_resp.json()["image"]["image_id"]

        meta_resp = client.get(f"/api/v1/images/{image_id}/metadata")
        assert meta_resp.status_code == 200
        assert meta_resp.json()["metadata"]["width"] == 400
        assert meta_resp.json()["metadata"]["aspect_ratio"] == 2.0

        quality_resp = client.get(f"/api/v1/images/{image_id}/quality")
        assert quality_resp.status_code == 200
        assert "laplacian_variance" in quality_resp.json()["quality"]["blur"]

        prep_resp = client.post(
            f"/api/v1/images/{image_id}/preprocess",
            json={"operations": ["grayscale", "resize"], "max_width": 200},
        )
        assert prep_resp.status_code == 200
        processed = prep_resp.json()["processed"]
        assert processed["width"] == 200
        assert processed["height"] == 100
        assert processed["channels"] == 1

        orig_preview = client.get(f"/api/v1/images/{image_id}/preview?variant=original")
        proc_preview = client.get(
            f"/api/v1/images/{image_id}/preview?variant=processed&processed_id={processed['processed_id']}"
        )
        assert orig_preview.status_code == 200
        assert orig_preview.content == png_bytes
        assert proc_preview.status_code == 200
        assert proc_preview.headers["content-type"] == "image/png"
    finally:
        app.dependency_overrides.clear()
