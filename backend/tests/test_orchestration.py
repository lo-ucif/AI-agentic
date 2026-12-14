"""Integration tests for Phase 08 LangGraph workflow, routing, and final result schema."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.orchestration import (
    SPECIALIST_AGENT_NAMES,
    analyze_screenshot,
    compute_overall_status,
    route_after_perception,
    route_after_specialists,
)
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult, SpecialistFinding


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="groq",
        llm_api_key="gsk_test_dummy_key_123456",
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="openai/gpt-oss-20b",
        ocr_default_language="eng",
        upload_dir=str(tmp_path / "uploads"),
        processed_dir=str(tmp_path / "processed"),
        annotated_dir=str(tmp_path / "annotated"),
        ocr_dir=str(tmp_path / "ocr"),
        perception_dir=str(tmp_path / "perception"),
    )


def _create_test_screenshot(path: Path) -> Path:
    img = Image.new("RGB", (800, 400), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=32)
    draw.text((50, 40), "Sign In", fill=(15, 23, 42), font=font)
    draw.text((50, 140), "Email", fill=(15, 23, 42), font=font)
    draw.text((50, 240), "Login", fill=(15, 23, 42), font=font)
    img.save(path, format="PNG")
    return path


def _mock_perception(image_id: str = "shot-1") -> MagicMock:
    mock = MagicMock()
    mock.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id=image_id,
        model="openai/gpt-oss-20b",
        vision_used=False,
        interface_description="Login interface with email and login controls.",
        components=[],
        limitations=["Text-only mode."],
        processing_time_ms=10,
    )
    return mock


def _mock_specialist(agent_name: str, *, with_finding: bool = True) -> MagicMock:
    mock = MagicMock()
    findings = (
        [
            SpecialistFinding(
                issue=f"{agent_name} observed spacing friction.",
                category=agent_name,
                severity="medium",
                evidence="OCR bounding boxes at y=140 and y=240.",
                recommendation=f"Improve {agent_name} clarity.",
                confidence=0.85,
                uncertain=False,
            )
        ]
        if with_finding
        else []
    )
    mock.run.return_value = SpecialistAgentResult(
        agent_name=agent_name,
        status="success",
        summary=f"{agent_name} summary.",
        findings=findings,
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.05},
    )
    return mock


def _mock_recommendation(captured_inputs: list[Any] | None = None) -> MagicMock:
    mock = MagicMock()

    def _consolidate(agent_results: list[Any], **kwargs: Any) -> SpecialistAgentResult:
        if captured_inputs is not None:
            captured_inputs.append((agent_results, kwargs))
        total = sum(len(r.findings) for r in agent_results)
        return SpecialistAgentResult(
            agent_name="recommendation",
            status="success",
            summary=f"Consolidated {total} findings across {len(agent_results)} specialist agents.",
            findings=[],
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.04},
        )

    mock.consolidate.side_effect = _consolidate
    return mock


def test_all_agents_execute_successfully_and_final_result_structure(tmp_path: Path) -> None:
    """1 & 10. Verify full end-to-end LangGraph workflow and unified final result structure."""
    shot = _create_test_screenshot(tmp_path / "login.png")
    captured: list[Any] = []
    agents = {
        "perception": _mock_perception("login-shot"),
        **{name: _mock_specialist(name, with_finding=True) for name in SPECIALIST_AGENT_NAMES},
        "recommendation": _mock_recommendation(captured),
    }

    result = analyze_screenshot(shot, image_id="login-shot", agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "success"
    assert isinstance(result["summary"], str) and result["summary"]
    assert result["perception"]["agent_name"] == "perception"
    assert set(result["specialist_results"].keys()) == set(SPECIALIST_AGENT_NAMES)
    for name in SPECIALIST_AGENT_NAMES:
        assert result["specialist_results"][name]["status"] == "success"
    assert result["recommendations"]["agent_name"] == "recommendation"
    assert result["errors"] == []

    meta = result["execution_metadata"]
    assert meta["workflow_id"]
    assert meta["status"] == "completed"
    assert meta["started_at"]
    assert meta["completed_at"]
    assert meta["execution_time"] >= 0.0
    assert all(status == "success" for status in meta["agents"].values())

    # RecommendationAgent received all 5 specialist results
    assert len(captured) == 1
    assert len(captured[0][0]) == 5


def test_empty_findings_from_all_specialist_agents(tmp_path: Path) -> None:
    """6. Verify workflow succeeds cleanly when all specialist agents return empty findings."""
    shot = _create_test_screenshot(tmp_path / "clean.png")
    agents = {
        "perception": _mock_perception("clean-shot"),
        **{name: _mock_specialist(name, with_finding=False) for name in SPECIALIST_AGENT_NAMES},
        "recommendation": _mock_recommendation(),
    }

    result = analyze_screenshot(shot, image_id="clean-shot", agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "success"
    assert result["errors"] == []
    for name in SPECIALIST_AGENT_NAMES:
        assert result["specialist_results"][name]["findings"] == []
    assert result["recommendations"]["findings"] == []


def test_recommendation_receives_partial_results_when_specialists_fail(tmp_path: Path) -> None:
    """5. Verify RecommendationAgent receives only successful specialist outputs on partial failure."""
    shot = _create_test_screenshot(tmp_path / "partial.png")
    captured: list[Any] = []

    failing_a11y = MagicMock()
    failing_a11y.run.side_effect = RuntimeError("Accessibility model error")

    agents = {
        "perception": _mock_perception("partial-shot"),
        "visual_design": _mock_specialist("visual_design"),
        "usability": _mock_specialist("usability"),
        "accessibility": failing_a11y,
        "ux_heuristics": _mock_specialist("ux_heuristics"),
        "content_architecture": _mock_specialist("content_architecture"),
        "recommendation": _mock_recommendation(captured),
    }

    result = analyze_screenshot(shot, image_id="partial-shot", agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "partial_success"
    assert len(captured) == 1
    received_agents = [r.agent_name for r in captured[0][0]]
    assert "accessibility" not in received_agents
    assert len(received_agents) == 4


def test_routing_helpers_unit_behavior() -> None:
    """Verify conditional routing and overall status computation directly."""
    ok_state = {
        "agent_statuses": {"perception": "success"},
        "perception_result": {"agent_name": "perception"},
        "image_metadata": {"width": 100, "height": 100},
    }
    assert route_after_perception(ok_state) == list(SPECIALIST_AGENT_NAMES)

    bad_state = {
        "agent_statuses": {"perception": "failed"},
        "perception_result": None,
        "image_metadata": None,
    }
    assert route_after_perception(bad_state) == "aggregate"
    assert route_after_specialists(bad_state) == "aggregate"
    assert compute_overall_status(bad_state) == "failed"
