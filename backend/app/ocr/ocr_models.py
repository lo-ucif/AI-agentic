"""Pydantic schemas for Tesseract OCR extraction, positioning, and status."""

from pydantic import BaseModel, Field, field_validator


class BoundingBox(BaseModel):
    """Pixel-space bounding box relative to the analyzed image dimensions."""

    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class ImageDimensions(BaseModel):
    """Width and height of the image processed by OCR."""

    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class OCRWord(BaseModel):
    """Single recognized word/token with confidence and layout coordinates."""

    text: str
    confidence: float = Field(..., ge=0.0, le=100.0)
    bounding_box: BoundingBox
    page_num: int | None = None
    block_num: int | None = None
    par_num: int | None = None
    line_num: int | None = None
    word_num: int | None = None


class OCRTextElement(BaseModel):
    """Grouped readable text line preserving constituent word coordinates."""

    text: str
    confidence: float = Field(..., ge=0.0, le=100.0)
    bounding_box: BoundingBox
    page_num: int | None = None
    block_num: int | None = None
    par_num: int | None = None
    line_num: int | None = None
    words: list[OCRWord] = Field(default_factory=list)


class OCRExtractionRequest(BaseModel):
    """Optional request parameters for executing OCR on an uploaded image."""

    language: str | None = Field(
        default=None,
        description="Tesseract language code(s), e.g. 'eng', 'fra', or 'eng+fra'.",
        examples=["eng"],
    )
    psm: int | None = Field(
        default=None,
        ge=0,
        le=13,
        description="Tesseract Page Segmentation Mode (0-13).",
        examples=[6],
    )
    use_processed: bool = Field(
        default=True,
        description="Use latest preprocessed image if available; otherwise use original upload.",
    )

    @field_validator("language")
    @classmethod
    def _validate_language_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("OCR language must not be blank.")
        return cleaned


class OCRExtractionResult(BaseModel):
    """Structured OCR output returned by OCRService and OCR API endpoints."""

    image_id: str
    status: str = "success"
    source_variant: str = "original"
    image_dimensions: ImageDimensions
    language: str
    psm: int
    total_detected_words: int = Field(..., ge=0)
    full_text: str
    detected_elements: list[OCRTextElement] = Field(default_factory=list)
    words: list[OCRWord] = Field(default_factory=list)
    processing_time_ms: int = Field(..., ge=0)


class OCRStatusResponse(BaseModel):
    """Status of the local Tesseract OCR installation and configured languages."""

    available: bool
    tesseract_installed: bool
    version: str | None = None
    tesseract_cmd: str | None = None
    configured_language: str
    default_psm: int
    supported_languages: list[str] = Field(default_factory=list)
    missing_configured_languages: list[str] = Field(default_factory=list)
    message: str
