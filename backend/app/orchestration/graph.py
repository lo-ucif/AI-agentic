"""LangGraph StateGraph construction, compilation, and public analyze_screenshot entry point."""

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.core.config import Settings
from app.orchestration.nodes import build_nodes
from app.orchestration.routing import route_after_perception
from app.orchestration.state import (
    SPECIALIST_AGENT_NAMES,
    AnalysisState,
    create_initial_state,
)


def build_analysis_graph(
    *,
    agents: dict[str, Any] | None = None,
    settings: Settings | None = None,
    progress_callback: Callable[[str, str], None] | None = None,
    cancel_event: Any | None = None,
) -> CompiledStateGraph:
    """Build and compile the LangGraph multi-agent UI/UX analysis workflow."""
    nodes = build_nodes(
        agents=agents,
        settings=settings,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )

    workflow = StateGraph(AnalysisState)
    for node_name, node_fn in nodes.items():
        workflow.add_node(node_name, node_fn)

    workflow.add_edge(START, "perception")
    workflow.add_conditional_edges(
        "perception",
        route_after_perception,
        [*SPECIALIST_AGENT_NAMES, "aggregate"],
    )
    workflow.add_edge(list(SPECIALIST_AGENT_NAMES), "browser")
    workflow.add_edge("browser", "recommendation")
    workflow.add_edge("recommendation", "validation")
    workflow.add_edge("validation", "aggregate")
    workflow.add_edge("aggregate", END)

    return workflow.compile()


@lru_cache(maxsize=1)
def get_compiled_graph() -> CompiledStateGraph:
    """Return a cached compiled default LangGraph instance."""
    return build_analysis_graph()


def analyze_screenshot(
    screenshot_path: str | Path,
    *,
    website_url: str | None = None,
    browser_options: dict[str, Any] | None = None,
    image_id: str | None = None,
    ocr_language: str | None = None,
    agents: dict[str, Any] | None = None,
    settings: Settings | None = None,
    initial_overrides: dict[str, Any] | None = None,
    progress_callback: Callable[[str, str], None] | None = None,
    cancel_event: Any | None = None,
) -> dict[str, Any]:
    """Initialize workflow state, invoke compiled LangGraph, and return unified JSON result."""
    initial_state = create_initial_state(
        str(screenshot_path),
        website_url=website_url,
        browser_options=browser_options,
        image_id=image_id,
        ocr_language=ocr_language,
    )
    if initial_overrides:
        initial_state.update(initial_overrides)  # type: ignore[typeddict-item]

    compiled = (
        get_compiled_graph()
        if agents is None and settings is None and progress_callback is None and cancel_event is None
        else build_analysis_graph(
            agents=agents,
            settings=settings,
            progress_callback=progress_callback,
            cancel_event=cancel_event,
        )
    )
    final_state = compiled.invoke(initial_state)

    final_result = final_state.get("final_result")
    if isinstance(final_result, dict):
        return final_result

    return {
        "status": "failed",
        "summary": "Workflow finished without producing a final_result.",
        "perception": final_state.get("perception_result"),
        "specialist_results": {
            name: final_state.get(f"{name}_result") for name in SPECIALIST_AGENT_NAMES
        },
        "browser_analysis": final_state.get("browser_result"),
        "recommendations": final_state.get("recommendation_result"),
        "validation": final_state.get("validation_result"),
        "errors": final_state.get("errors", []),
        "execution_metadata": {
            "workflow_id": final_state.get("workflow_id"),
            "status": "failed",
            "started_at": final_state.get("started_at"),
            "completed_at": final_state.get("completed_at"),
            "execution_time": 0.0,
            "agents": final_state.get("agent_statuses", {}),
        },
    }
