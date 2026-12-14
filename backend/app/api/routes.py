"""API routes for LLM connection testing (Phase 02) and image processing (Phase 03)."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings, get_settings
from app.core.exceptions import ImageTooLargeError
from app.services.llm_service import LLMService, get_llm_service
from app.vision.image_loader import detect_image_format
from app.vision.image_metadata import extract_image_metadata
from app.vision.image_preprocessor import preprocess_image_file
from app.vision.image_quality import analyze_image_quality
from app.vision.image_validator import (
    FORMAT_TO_MEDIA_TYPE,
    find_processed_image,
    find_uploaded_image,
    normalize_format_name,
    save_validated_upload,
)

router = APIRouter(prefix="/api/v1")


class LLMStatusResponse(BaseModel):
    """Non-sensitive view of the active LLM configuration."""

    configured: bool
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    temperature: float
    max_tokens: int
    timeout: float


class LLMTestRequest(BaseModel):
    """Request payload for testing LLM text generation."""

    prompt: str = Field(
        ...,
        min_length=1,
        description="Text prompt sent to the configured LLM provider.",
        examples=["Explain what usability means in UI/UX design."],
    )

    @field_validator("prompt")
    @classmethod
    def _validate_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompt must not be empty or whitespace only.")
        return value


class LLMTestResponse(BaseModel):
    """Response payload returned by the LLM test endpoint."""

    success: bool = True
    model: str
    response: str


class CropBoxRequest(BaseModel):
    """Optional crop rectangle in pixel coordinates."""

    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class ImagePreprocessRequest(BaseModel):
    """Request body specifying preprocessing operations to execute."""

    operations: list[str] = Field(
        ...,
        min_length=1,
        description="Ordered list of operations: resize, grayscale, normalize, crop, color_space.",
        examples=[["grayscale", "resize"]],
    )
    max_width: int | None = Field(default=None, gt=0)
    max_height: int | None = Field(default=None, gt=0)
    crop: CropBoxRequest | None = None
    color_space: str | None = None


@router.get("/llm/status", response_model=LLMStatusResponse, tags=["LLM"])
def get_llm_status(settings: Settings = Depends(get_settings)) -> LLMStatusResponse:
    """Return configured LLM provider and model without exposing the API key."""
    return LLMStatusResponse(
        configured=settings.is_llm_configured(),
        provider=settings.llm_provider or None,
        model=settings.llm_model or None,
        base_url=settings.llm_base_url or None,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout,
    )


@router.post("/llm/test", response_model=LLMTestResponse, tags=["LLM"])
def test_llm_connection(
    payload: LLMTestRequest,
    service: LLMService = Depends(get_llm_service),
) -> LLMTestResponse:
    """Send a test prompt to the configured LLM and return its generated response."""
    result = service.generate_response(payload.prompt)
    return LLMTestResponse(
        success=result["success"],
        model=result["model"],
        response=result["content"],
    )


async def _read_upload_with_limit(file: UploadFile, max_bytes: int) -> bytes:
    """Read uploaded file incrementally and reject early if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 64 * 1024

    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            max_mb = max_bytes / (1024 * 1024)
            raise ImageTooLargeError(
                f"Uploaded image exceeds maximum allowed size of {max_mb:g} MB."
            )
        chunks.append(chunk)

    return b"".join(chunks)


@router.post("/images/upload", tags=["Images"])
async def upload_image(
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Upload, validate, and store a screenshot image."""
    try:
        data = await _read_upload_with_limit(file, settings.max_image_size_bytes)
    finally:
        await file.close()

    stored = save_validated_upload(data, file.filename, settings=settings)
    return {
        "success": True,
        "message": "Image uploaded successfully",
        "image": {
            "image_id": stored.image_id,
            "filename": stored.original_filename,
            "width": stored.width,
            "height": stored.height,
            "format": stored.format,
            "channels": stored.channels,
        },
    }


@router.get("/images/{image_id}/metadata", tags=["Images"])
def get_image_metadata(
    image_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Retrieve extracted metadata for a stored uploaded image."""
    image_path, original_filename = find_uploaded_image(image_id, settings=settings)
    metadata = extract_image_metadata(image_path)
    return {
        "success": True,
        "image_id": image_id,
        "filename": original_filename,
        "metadata": metadata.to_dict(),
    }


@router.post("/images/{image_id}/preprocess", tags=["Images"])
def preprocess_image(
    image_id: str,
    payload: ImagePreprocessRequest,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Execute selected preprocessing operations and save processed output separately."""
    source_path, _ = find_uploaded_image(image_id, settings=settings)
    crop_box = (
        (payload.crop.x, payload.crop.y, payload.crop.width, payload.crop.height)
        if payload.crop is not None
        else None
    )
    result = preprocess_image_file(
        source_path=source_path,
        output_dir=settings.get_processed_dir(),
        image_id=image_id,
        operations=payload.operations,
        max_width=payload.max_width,
        max_height=payload.max_height,
        crop_box=crop_box,
        color_space=payload.color_space,
    )
    return {
        "success": True,
        "message": "Image preprocessed successfully",
        "processed": result.to_dict(),
    }


@router.get("/images/{image_id}/quality", tags=["Images"])
def get_image_quality(
    image_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Analyze technical image quality indicators without making usability judgments."""
    image_path, original_filename = find_uploaded_image(image_id, settings=settings)
    quality = analyze_image_quality(image_path)
    return {
        "success": True,
        "image_id": image_id,
        "filename": original_filename,
        "quality": quality,
    }


@router.get("/images/{image_id}/preview", tags=["Images"])
def preview_image(
    image_id: str,
    variant: Literal["original", "processed"] = Query(default="original"),
    processed_id: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Securely preview either the original uploaded image or a processed version."""
    if variant == "processed":
        target_path = find_processed_image(image_id, processed_id=processed_id, settings=settings)
        download_name = target_path.name
    else:
        target_path, download_name = find_uploaded_image(image_id, settings=settings)

    detected_fmt = normalize_format_name(detect_image_format(target_path) or "")
    media_type = FORMAT_TO_MEDIA_TYPE.get(detected_fmt, "application/octet-stream")
    return FileResponse(path=target_path, media_type=media_type, filename=download_name)
