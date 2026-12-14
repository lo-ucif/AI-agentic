"""Pydantic schemas package for specialized AI Agent inputs and outputs."""

from app.schemas.perception import (
    COMPONENT_TYPES,
    ComponentType,
    DetectedComponent,
    InterfaceRegion,
    PerceptionAnalyzeRequest,
    PerceptionBoundingBox,
    PerceptionFinding,
    PerceptionInput,
    PerceptionObservation,
    PerceptionResult,
    PerceptionStatusResponse,
)

__all__ = [
    "COMPONENT_TYPES",
    "ComponentType",
    "DetectedComponent",
    "InterfaceRegion",
    "PerceptionAnalyzeRequest",
    "PerceptionBoundingBox",
    "PerceptionFinding",
    "PerceptionInput",
    "PerceptionObservation",
    "PerceptionResult",
    "PerceptionStatusResponse",
]
