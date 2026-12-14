"""Conditional routing and workflow status helpers for LangGraph orchestration."""

from pydantic import ValidationError

from app.orchestration.state import (
    SPECIALIST_AGENT_NAMES,
    AnalysisState,
    WorkflowStatus,
)
from app.schemas.specialist_agents import SpecialistAgentResult


def route_after_perception(state: AnalysisState) -> list[str] | str:
    """Fan out to the five specialist agents on success, or stop at aggregate on failure."""
    statuses = state.get("agent_statuses", {})
    perception_ok = (
        statuses.get("perception") == "success"
        and state.get("perception_result") is not None
    )
    has_inputs = (
        state.get("image_metadata") is not None
        or state.get("ocr_text") is not None
    )

    if perception_ok and has_inputs:
        return list(SPECIALIST_AGENT_NAMES)
    return "aggregate"


def get_successful_specialist_results(state: AnalysisState) -> list[SpecialistAgentResult]:
    """Collect validated SpecialistAgentResult objects from successful specialist branches."""
    statuses = state.get("agent_statuses", {})
    results: list[SpecialistAgentResult] = []

    for agent_name in SPECIALIST_AGENT_NAMES:
        if statuses.get(agent_name) != "success":
            continue
        raw = state.get(f"{agent_name}_result")
        if not isinstance(raw, dict):
            continue
        try:
            results.append(SpecialistAgentResult.model_validate(raw))
        except ValidationError:
            continue

    return results


def has_usable_specialist_results(state: AnalysisState) -> bool:
    """Return True if at least one specialist agent succeeded with a valid result."""
    return len(get_successful_specialist_results(state)) > 0


def route_after_specialists(state: AnalysisState) -> str:
    """Route to recommendation when usable specialist results exist, else skip to aggregate."""
    if has_usable_specialist_results(state):
        return "recommendation"
    return "aggregate"


def compute_overall_status(state: AnalysisState) -> WorkflowStatus:
    """Compute workflow-level outcome: success, partial_success, or failed."""
    statuses = state.get("agent_statuses", {})

    if statuses.get("perception") != "success":
        return "failed"

    specialist_outcomes = [statuses.get(name) for name in SPECIALIST_AGENT_NAMES]
    successful_count = sum(1 for s in specialist_outcomes if s == "success")
    has_browser = bool(state.get("website_url"))
    browser_ok = (not has_browser) or statuses.get("browser") == "success"

    if successful_count == 0 and not (has_browser and statuses.get("browser") == "success"):
        return "failed"

    rec_status = statuses.get("recommendation")
    if successful_count == len(SPECIALIST_AGENT_NAMES) and rec_status == "success" and browser_ok:
        return "success"

    return "partial_success"
