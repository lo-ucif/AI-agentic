"""Pydantic schemas for the Phase 06 Interface Perception Agent."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.ocr.ocr_models import OCRExtractionResult
from app.vision.image_metadata import ImageMetadata

COMPONENT_TYPES: tuple[str, ...] = (
    "button",
    "input",
    "textarea",
    "checkbox",
    "radio_button",
    "dropdown",
    "navigation",
    "heading",
    "paragraph",
    "label",
    "image",
    "icon",
    "card",
    "form",
    "modal",
    "table",
    "list",
    "container",
    "other",
)

ComponentType = Literal[
    "button",
    "input",
    "textarea",
    "checkbox",
    "radio_button",
    "dropdown",
    "navigation",
    "heading",
    "paragraph",
    "label",
    "image",
    "icon",
    "card",
    "form",
    "modal",
    "table",
    "list",
    "container",
    "other",
]


class PerceptionBoundingBox(BaseModel):
    """Non-negative pixel-space bounding box bounded by original screenshot dimensions."""

    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)

    def fits_within(self, image_width: int, image_height: int) -> bool:
        """Return True when the box does not exceed screenshot boundaries."""
        return (
            self.x >= 0
            and self.y >= 0
            and (self.x + self.width) <= image_width
            and (self.y + self.height) <= image_height
        )


class InterfaceRegion(BaseModel):
    """Major structural region identified in the interface."""

    region_id: str | None = None
    name: str
    description: str
    bounding_box: PerceptionBoundingBox | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class DetectedComponent(BaseModel):
    """Recognized UI component grounded in visual and/or OCR evidence."""

    id: str
    type: ComponentType = "other"
    label: str | None = None
    visible_text: str | None = None
    region: str | None = None
    bounding_box: PerceptionBoundingBox | None = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence_source: str = "ocr"
    evidence_description: str | None = None
    verification_status: str = "confirmed"


class PerceptionObservation(BaseModel):
    """Structured neutral observation produced by the Perception Agent."""

    description: str
    evidence_source: str | None = None
    bounding_box: PerceptionBoundingBox | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class PerceptionFinding(BaseModel):
    """Optional structured finding entry aligned with the shared agent schema."""

    id: str
    title: str
    description: str
    affected_element: str | None = None
    severity: Literal["critical", "high", "medium", "low", "informational"] = "informational"
    confidence: float = Field(..., ge=0.0, le=1.0)
    verification_status: str = "needs_review"


class ImageDimensionsSummary(BaseModel):
    """Original screenshot width and height."""

    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)


class PerceptionInput(BaseModel):
    """Normalized multimodal/OCR input bundle passed to the Perception Agent."""

    image_id: str
    image_dimensions: ImageDimensionsSummary
    image_format: str | None = None
    metadata: dict[str, Any]
    quality: dict[str, Any] | None = None
    ocr: OCRExtractionResult

    @classmethod
    def from_sources(
        cls,
        *,
        image_id: str,
        metadata: ImageMetadata,
        ocr: OCRExtractionResult,
        quality: dict[str, Any] | None = None,
    ) -> "PerceptionInput":
        """Build a validated PerceptionInput from Phase 03 metadata/quality and Phase 04 OCR."""
        return cls(
            image_id=image_id,
            image_dimensions=ImageDimensionsSummary(
                width=metadata.width,
                height=metadata.height,
            ),
            image_format=metadata.format,
            metadata=metadata.to_dict(),
            quality=quality,
            ocr=ocr,
        )


class PerceptionAnalyzeRequest(BaseModel):
    """Optional request parameters for POST /api/v1/agents/perception/{image_id}/analyze."""

    use_vision: bool | None = Field(
        default=None,
        description=(
            "Optional override: true requires vision support, false forces OCR+metadata only, "
            "null auto-detects model capability."
        ),
    )
    model: str | None = Field(
        default=None,
        description="Optional model override for this perception run.",
    )


class PerceptionResult(BaseModel):
    """Validated output schema returned by the Interface Perception Agent."""

    agent_name: str = "perception"
    status: Literal["success", "partial", "error"] = "success"
    image_id: str
    model: str | None = None
    vision_used: bool = False
    platform_hint: str | None = None
    interface_description: str
    interface_regions: list[InterfaceRegion] = Field(default_factory=list)
    components: list[DetectedComponent] = Field(default_factory=list)
    observations: list[PerceptionObservation] = Field(default_factory=list)
    uncertainties: list[dict[str, Any] | str] = Field(default_factory=list)
    findings: list[PerceptionFinding] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    processing_time_ms: int = Field(default=0, ge=0)


class PerceptionStatusResponse(BaseModel):
    """Diagnostic status of the Interface Perception Agent and its dependencies."""

    available: bool
    agent_name: str = "perception"
    prompt_available: bool
    llm_configured: bool
    configured_provider: str | None = None
    configured_model: str | None = None
    vision_supported: bool
    ocr_available: bool
    message: str
