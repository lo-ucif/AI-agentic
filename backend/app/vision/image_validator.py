"""Secure upload validation, filename sanitization, and storage helpers."""

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import re
from uuid import uuid4

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    CorruptedImageError,
    ImageNotFoundError,
    ImageTooLargeError,
    ImageValidationError,
    UnsupportedImageFormatError,
)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

_FORMAT_TO_CANONICAL: dict[str, str] = {
    "PNG": "PNG",
    "JPG": "JPEG",
    "JPEG": "JPEG",
    "WEBP": "WEBP",
}

_FORMAT_TO_EXTENSION: dict[str, str] = {
    "PNG": "png",
    "JPEG": "jpg",
    "WEBP": "webp",
}

FORMAT_TO_MEDIA_TYPE: dict[str, str] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}


@dataclass(slots=True)
class ValidatedImageInfo:
    """Validated binary image details independent of client-supplied MIME types."""

    format: str
    width: int
    height: int
    channels: int
    file_size: int


@dataclass(slots=True)
class StoredUploadResult:
    """Details of a validated and safely stored upload."""

    image_id: str
    original_filename: str
    stored_filename: str
    stored_path: Path
    format: str
    width: int
    height: int
    channels: int
    file_size: int


def normalize_format_name(fmt: str) -> str:
    """Normalize format aliases such as JPG -> JPEG."""
    cleaned = fmt.strip().lstrip(".").upper()
    return _FORMAT_TO_CANONICAL.get(cleaned, cleaned)


def sanitize_filename(filename: str | None) -> str:
    """Sanitize a client-supplied filename and prevent path traversal."""
    if not filename or "\x00" in filename:
        raise ImageValidationError("Invalid or empty filename.")

    # Normalize Windows/POSIX separators before taking only the leaf filename.
    leaf = filename.replace("\\", "/").split("/")[-1].strip()
    if not leaf or leaf in {".", ".."}:
        raise ImageValidationError("Invalid filename.")

    sanitized = _SAFE_FILENAME_RE.sub("_", leaf).strip("._")
    if not sanitized or "." not in sanitized:
        raise ImageValidationError("Filename must include a valid image extension.")

    return sanitized


def validate_extension(filename: str, supported_formats: Sequence[str]) -> str:
    """Validate that the sanitized filename has a supported image extension."""
    sanitized = sanitize_filename(filename)
    ext = Path(sanitized).suffix.lstrip(".").upper()
    if not ext:
        raise UnsupportedImageFormatError("Missing image file extension.")

    allowed_raw = {fmt.strip().upper() for fmt in supported_formats}
    allowed_canonical = {normalize_format_name(fmt) for fmt in allowed_raw}
    canonical_ext = normalize_format_name(ext)

    if ext not in allowed_raw and canonical_ext not in allowed_canonical:
        allowed_str = ", ".join(sorted(allowed_raw))
        raise UnsupportedImageFormatError(
            f"Unsupported image extension '.{ext.lower()}'. Supported formats: {allowed_str}."
        )
    return canonical_ext


def validate_size(data: bytes, max_bytes: int) -> None:
    """Validate that uploaded bytes are non-empty and within the configured limit."""
    if not data:
        raise ImageValidationError("Uploaded image file is empty.")
    if len(data) > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        raise ImageTooLargeError(
            f"Uploaded image exceeds maximum allowed size of {max_mb:g} MB."
        )


def validate_image_content(
    data: bytes,
    *,
    supported_formats: Sequence[str],
    expected_format: str | None = None,
) -> ValidatedImageInfo:
    """Verify actual binary image content using both Pillow and OpenCV."""
    if not data:
        raise ImageValidationError("Uploaded image file is empty.")

    allowed_canonical = {normalize_format_name(fmt) for fmt in supported_formats}

    try:
        with Image.open(BytesIO(data)) as verify_img:
            detected_format = normalize_format_name(verify_img.format or "")
            verify_img.verify()

        with Image.open(BytesIO(data)) as loaded_img:
            loaded_img.load()
            width, height = loaded_img.size
    except UnidentifiedImageError as exc:
        raise CorruptedImageError("File is not a valid or readable image.") from exc
    except (OSError, SyntaxError, ValueError) as exc:
        raise CorruptedImageError("Image file appears corrupted or truncated.") from exc

    if not detected_format or detected_format not in allowed_canonical:
        allowed_str = ", ".join(sorted({fmt.upper() for fmt in supported_formats}))
        raise UnsupportedImageFormatError(
            f"Unsupported image format '{detected_format or 'unknown'}'. "
            f"Supported formats: {allowed_str}."
        )

    if expected_format is not None and normalize_format_name(expected_format) != detected_format:
        raise ImageValidationError(
            f"Image file extension ({expected_format}) does not match actual image format ({detected_format})."
        )

    np_buffer = np.frombuffer(data, dtype=np.uint8)
    cv_img = cv2.imdecode(np_buffer, cv2.IMREAD_UNCHANGED)
    if cv_img is None or cv_img.size == 0 or cv_img.ndim not in (2, 3):
        raise CorruptedImageError("OpenCV failed to decode the uploaded image.")

    channels = 1 if cv_img.ndim == 2 else int(cv_img.shape[2])
    if width <= 0 or height <= 0:
        raise CorruptedImageError("Decoded image has invalid zero dimensions.")

    return ValidatedImageInfo(
        format=detected_format,
        width=int(width),
        height=int(height),
        channels=channels,
        file_size=len(data),
    )


def validate_safe_id(identifier: str, label: str = "image_id") -> str:
    """Validate that an identifier contains no path traversal or unsafe characters."""
    if not identifier or not _SAFE_ID_RE.match(identifier):
        raise ImageValidationError(f"Invalid {label}.")
    return identifier


def safe_resolve_storage_path(directory: Path, filename: str) -> Path:
    """Resolve a filename inside directory and verify it cannot escape directory."""
    base_dir = directory.resolve()
    candidate = (base_dir / filename).resolve()
    if not candidate.is_relative_to(base_dir):
        raise ImageValidationError("Unsafe storage path detected.")
    return candidate


def generate_unique_image_id() -> str:
    """Generate a collision-free, URL-safe unique image identifier."""
    return uuid4().hex


def save_validated_upload(
    data: bytes,
    original_filename: str | None,
    settings: Settings | None = None,
) -> StoredUploadResult:
    """Validate an uploaded image and store it under a unique safe filename."""
    cfg = settings or get_settings()

    sanitized_name = sanitize_filename(original_filename)
    expected_fmt = validate_extension(sanitized_name, cfg.supported_image_formats)
    validate_size(data, cfg.max_image_size_bytes)
    validated = validate_image_content(
        data,
        supported_formats=cfg.supported_image_formats,
        expected_format=expected_fmt,
    )

    image_id = generate_unique_image_id()
    ext = _FORMAT_TO_EXTENSION.get(validated.format, Path(sanitized_name).suffix.lstrip(".").lower())
    stored_filename = f"{image_id}.{ext}"

    upload_dir = cfg.get_upload_dir()
    stored_path = safe_resolve_storage_path(upload_dir, stored_filename)
    stored_path.write_bytes(data)

    meta_path = safe_resolve_storage_path(upload_dir, f"{image_id}.meta.json")
    meta_payload = {
        "image_id": image_id,
        "original_filename": sanitized_name,
        "stored_filename": stored_filename,
        "format": validated.format,
    }
    meta_path.write_text(json.dumps(meta_payload), encoding="utf-8")

    return StoredUploadResult(
        image_id=image_id,
        original_filename=sanitized_name,
        stored_filename=stored_filename,
        stored_path=stored_path,
        format=validated.format,
        width=validated.width,
        height=validated.height,
        channels=validated.channels,
        file_size=validated.file_size,
    )


def find_uploaded_image(image_id: str, settings: Settings | None = None) -> tuple[Path, str]:
    """Locate an uploaded image file by image_id and return (path, original_filename)."""
    cfg = settings or get_settings()
    safe_id = validate_safe_id(image_id, "image_id")
    upload_dir = cfg.get_upload_dir()

    matches = [
        p
        for p in upload_dir.glob(f"{safe_id}.*")
        if p.is_file() and not p.name.endswith(".meta.json")
    ]
    if not matches:
        raise ImageNotFoundError(f"Image '{safe_id}' was not found.")

    image_path = safe_resolve_storage_path(upload_dir, matches[0].name)
    original_filename = image_path.name

    meta_path = safe_resolve_storage_path(upload_dir, f"{safe_id}.meta.json")
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(meta.get("original_filename"), str) and meta["original_filename"]:
                original_filename = meta["original_filename"]
        except (OSError, ValueError):
            pass

    return image_path, original_filename


def find_processed_image(
    image_id: str,
    processed_id: str | None = None,
    settings: Settings | None = None,
) -> Path:
    """Locate a processed image for image_id (by processed_id or most recent)."""
    cfg = settings or get_settings()
    safe_image_id = validate_safe_id(image_id, "image_id")
    processed_dir = cfg.get_processed_dir()

    if processed_id is not None:
        safe_proc_id = validate_safe_id(processed_id, "processed_id")
        matches = [p for p in processed_dir.glob(f"{safe_image_id}_{safe_proc_id}.*") if p.is_file()]
    else:
        matches = sorted(
            (p for p in processed_dir.glob(f"{safe_image_id}_*") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

    if not matches:
        raise ImageNotFoundError(f"No processed image found for '{safe_image_id}'.")

    return safe_resolve_storage_path(processed_dir, matches[0].name)
