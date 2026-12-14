"""Pydantic schemas for the Phase 07 specialist UI/UX analysis agents."""

from typing import Any, Literal

from pydantic import BaseModel, Field

SpecialistSeverity = Literal["critical", "high", "medium", "low", "info"]


class SpecialistFinding(BaseModel):
    """Standardized finding produced by any specialist UI/UX agent."""

    issue: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    severity: SpecialistSeverity = "medium"
    evidence: str = Field(..., min_length=1)
    recommendation: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    uncertain: bool = False


class HeuristicEvaluationItem(BaseModel):
    """Structured per-heuristic evaluation entry for UXHeuristicsAgent."""

    heuristic_number: int = Field(..., ge=1, le=10)
    heuristic_name: str
    evaluation: str
    detected_issue: str | None = None
    severity: SpecialistSeverity = "info"
    recommendation: str | None = None
    uncertain: bool = False


class ExecutionMetadata(BaseModel):
    """Execution metadata recorded for every specialist agent run."""

    model: str
    execution_time: float = Field(..., ge=0.0)
    vision_used: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None


class SpecialistAgentInput(BaseModel):
    """Reusable input bundle combining Phase 03/04/06 outputs for specialist agents."""

    image_id: str | None = None
    image_dimensions: dict[str, int] | None = None
    image_format: str | None = None
    metadata: dict[str, Any] | None = None
    quality: dict[str, Any] | None = None
    ocr: dict[str, Any] | None = None
    perception: dict[str, Any] | None = None
    extra_context: dict[str, Any] | None = None

    def has_screenshot_context(self) -> bool:
        """Return True when at least one piece of screenshot/OCR/perception data is present."""
        return any(
            item is not None and item != {}
            for item in (
                self.image_dimensions,
                self.metadata,
                self.quality,
                self.ocr,
                self.perception,
            )
        )


class SpecialistAgentResult(BaseModel):
    """Standardized JSON response returned by all Phase 07 specialist agents."""

    agent_name: str
    status: Literal["success", "partial", "error"] = "success"
    summary: str
    findings: list[SpecialistFinding] = Field(default_factory=list)
    heuristic_evaluations: list[HeuristicEvaluationItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    execution_metadata: ExecutionMetadata
