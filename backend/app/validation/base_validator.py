"""Base validator contract, configurable validation parameters, and shared context models."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.core.config import Settings, get_settings

ValidationStatus = Literal[
    "validated",
    "needs_review",
    "rejected",
    "duplicate",
    "uncertain",
]

EvidenceSourceType = Literal[
    "screenshot",
    "OCR",
    "browser",
    "accessibility inspection",
    "AI analysis",
]

VALID_SEVERITIES: tuple[str, ...] = ("critical", "high", "medium", "low", "info")

DEFAULT_QUALITY_WEIGHTS: dict[str, float] = {
    "evidence_completeness": 0.25,
    "confidence_quality": 0.20,
    "finding_consistency": 0.20,
    "uniqueness": 0.10,
    "recommendation_relevance": 0.15,
    "validation_coverage": 0.10,
}


class ValidationConfig(BaseModel):
    """Configurable thresholds and quality scoring weights for Phase 10 validation."""

    high_confidence_threshold: float = Field(default=0.90, ge=0.0, le=1.0)
    good_confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    moderate_confidence_threshold: float = Field(default=0.50, ge=0.0, le=1.0)
    duplicate_similarity_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    quality_weights: dict[str, float] = Field(
        default_factory=lambda: dict(DEFAULT_QUALITY_WEIGHTS)
    )

    @model_validator(mode="after")
    def _validate_thresholds_and_weights(self) -> "ValidationConfig":
        if not (
            0.0
            <= self.moderate_confidence_threshold
            <= self.good_confidence_threshold
            <= self.high_confidence_threshold
            <= 1.0
        ):
            raise ValueError(
                "Confidence thresholds must satisfy 0.0 <= moderate <= good <= high <= 1.0."
            )

        required_keys = set(DEFAULT_QUALITY_WEIGHTS.keys())
        if set(self.quality_weights.keys()) != required_keys:
            raise ValueError(
                f"quality_weights must contain exact keys: {sorted(required_keys)}"
            )
        if any(w < 0.0 for w in self.quality_weights.values()):
            raise ValueError("All quality scoring weights must be non-negative.")
        if sum(self.quality_weights.values()) <= 0.0:
            raise ValueError("Sum of quality scoring weights must be greater than 0.")
        return self

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "ValidationConfig":
        """Build ValidationConfig from application Settings."""
        cfg = settings or get_settings()
        return cls(
            high_confidence_threshold=cfg.validation_confidence_high,
            good_confidence_threshold=cfg.validation_confidence_good,
            moderate_confidence_threshold=cfg.validation_confidence_moderate,
            duplicate_similarity_threshold=cfg.validation_duplicate_threshold,
        )


@dataclass
class NormalizedFinding:
    """Mutable audit wrapper around an extracted specialist finding, preserving the original."""

    finding_id: str
    source_agent: str
    issue: str
    category: str
    severity: str
    evidence: str
    recommendation: str
    confidence: float | None
    uncertain: bool
    raw: dict[str, Any] = field(default_factory=dict)

    source_agents: list[str] = field(default_factory=list)
    evidence_source: EvidenceSourceType = "AI analysis"
    evidence_quality: str = "unchecked"
    verification_status: str = "unverified"
    confidence_tier: str = "unknown"
    severity_assessment: str = "unchecked"
    recommended_severity: str | None = None
    validation_status: ValidationStatus = "validated"
    validation_reasons: list[str] = field(default_factory=list)
    duplicate_of: str | None = None
    contradiction_with: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.source_agents:
            self.source_agents = [self.source_agent]

    def add_reason(self, reason: str) -> None:
        if reason and reason not in self.validation_reasons:
            self.validation_reasons.append(reason)

    def escalate_status(self, new_status: ValidationStatus) -> None:
        """Apply stricter validation status without silently overwriting stronger rejections."""
        priority = {
            "validated": 0,
            "uncertain": 1,
            "needs_review": 2,
            "duplicate": 3,
            "rejected": 4,
        }
        if priority[new_status] > priority[self.validation_status]:
            self.validation_status = new_status

    def to_dict(self) -> dict[str, Any]:
        """Serialize finding validation record for structured Phase 10 JSON output."""
        return {
            "finding_id": self.finding_id,
            "source_agent": self.source_agent,
            "source_agents": list(self.source_agents),
            "issue": self.issue,
            "category": self.category,
            "severity": self.severity,
            "recommended_severity": self.recommended_severity,
            "severity_assessment": self.severity_assessment,
            "evidence": self.evidence,
            "evidence_source": self.evidence_source,
            "evidence_quality": self.evidence_quality,
            "verification_status": self.verification_status,
            "recommendation": self.recommendation,
            "confidence": self.confidence,
            "confidence_tier": self.confidence_tier,
            "confidence_is_estimated": True,
            "uncertain": self.uncertain,
            "validation_status": self.validation_status,
            "validation_reasons": list(self.validation_reasons),
            "duplicate_of": self.duplicate_of,
            "contradiction_with": list(self.contradiction_with),
        }


@dataclass
class ValidationContext:
    """Shared context passed sequentially across the Phase 10 validator modules."""

    analysis_result: dict[str, Any]
    config: ValidationConfig
    perception: dict[str, Any] | None = None
    specialist_results: dict[str, Any] = field(default_factory=dict)
    browser_analysis: dict[str, Any] | None = None
    recommendations: dict[str, Any] | None = None
    findings: list[NormalizedFinding] = field(default_factory=list)
    duplicate_groups: list[dict[str, Any]] = field(default_factory=list)
    contradictions: list[dict[str, Any]] = field(default_factory=list)
    recommendation_validation: list[dict[str, Any]] = field(default_factory=list)
    quality_metrics: dict[str, Any] = field(default_factory=dict)
    overall_quality_score: int = 0


class BaseValidator(ABC):
    """Abstract base class for single-responsibility Phase 10 validators."""

    name: str = "base"

    @abstractmethod
    def validate(self, context: ValidationContext) -> dict[str, Any]:
        """Run this validator against the shared ValidationContext."""
        raise NotImplementedError
