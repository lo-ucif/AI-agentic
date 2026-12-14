"""Centralized LangGraph shared state definition and reducers for Phase 08."""

from datetime import datetime, timezone
import operator
import time
from typing import Annotated, Any, Literal, TypedDict
from uuid import uuid4

AgentStatus = Literal["pending", "running", "success", "failed", "skipped"]
WorkflowStatus = Literal["pending", "running", "success", "partial_success", "failed"]

SPECIALIST_AGENT_NAMES: tuple[str, ...] = (
    "visual_design",
    "usability",
    "accessibility",
    "ux_heuristics",
    "content_architecture",
)

ALL_WORKFLOW_AGENTS: tuple[str, ...] = (
    "perception",
    *SPECIALIST_AGENT_NAMES,
    "recommendation",
    "validation",
)


def merge_agent_statuses(
    left: dict[str, str] | None,
    right: dict[str, str] | None,
) -> dict[str, str]:
    """Reducer merging per-agent status updates safely across parallel LangGraph branches."""
    merged = dict(left or {})
    if right:
        merged.update(right)
    return merged


class AnalysisState(TypedDict, total=False):
    """Shared LangGraph workflow state across Perception, Specialists, and Recommendation."""

    workflow_id: str
    started_at: str
    started_perf: float
    completed_at: str | None

    screenshot_path: str
    website_url: str | None
    browser_options: dict[str, Any] | None
    image_id: str
    ocr_language: str | None

    image_metadata: dict[str, Any] | None
    image_quality: dict[str, Any] | None
    ocr_text: dict[str, Any] | None

    perception_result: dict[str, Any] | None
    visual_design_result: dict[str, Any] | None
    usability_result: dict[str, Any] | None
    accessibility_result: dict[str, Any] | None
    ux_heuristics_result: dict[str, Any] | None
    content_architecture_result: dict[str, Any] | None
    browser_result: dict[str, Any] | None
    recommendation_result: dict[str, Any] | None
    validation_result: dict[str, Any] | None

    errors: Annotated[list[dict[str, Any]], operator.add]
    agent_statuses: Annotated[dict[str, str], merge_agent_statuses]
    execution_status: str
    final_result: dict[str, Any] | None


def create_initial_state(
    screenshot_path: str,
    *,
    website_url: str | None = None,
    browser_options: dict[str, Any] | None = None,
    image_id: str | None = None,
    ocr_language: str | None = None,
    workflow_id: str | None = None,
) -> AnalysisState:
    """Construct a clean initial AnalysisState for a LangGraph workflow run."""
    now_iso = datetime.now(timezone.utc).isoformat()
    wf_id = workflow_id or uuid4().hex
    resolved_image_id = image_id or wf_id[:12]

    statuses = {name: "pending" for name in ALL_WORKFLOW_AGENTS}
    if website_url and website_url.strip():
        statuses["browser"] = "pending"

    return AnalysisState(
        workflow_id=wf_id,
        started_at=now_iso,
        started_perf=time.perf_counter(),
        completed_at=None,
        screenshot_path=screenshot_path,
        website_url=website_url.strip() if website_url and website_url.strip() else None,
        browser_options=browser_options,
        image_id=resolved_image_id,
        ocr_language=ocr_language,
        image_metadata=None,
        image_quality=None,
        ocr_text=None,
        perception_result=None,
        visual_design_result=None,
        usability_result=None,
        accessibility_result=None,
        ux_heuristics_result=None,
        content_architecture_result=None,
        browser_result=None,
        recommendation_result=None,
        validation_result=None,
        errors=[],
        agent_statuses=statuses,
        execution_status="running",
        final_result=None,
    )
