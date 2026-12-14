"""Error handling tests for Phase 08 LangGraph orchestration."""

from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.core.exceptions import (
    InvalidLLMResponseError,
    LLMAuthenticationError,
    LLMConnectionError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTimeoutError,
)
from app.orchestration import SPECIALIST_AGENT_NAMES, analyze_screenshot
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="groq",
        llm_api_key="gsk_super_secret_should_never_leak_999",
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="openai/gpt-oss-20b",
        ocr_default_language="eng",
        upload_dir=str(tmp_path / "uploads"),
        processed_dir=str(tmp_path / "processed"),
        annotated_dir=str(tmp_path / "annotated"),
        ocr_dir=str(tmp_path / "ocr"),
        perception_dir=str(tmp_path / "perception"),
    )


def _create_screenshot(path: Path) -> Path:
    img = Image.new("RGB", (600, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), "Checkout", fill=(0, 0, 0), font=ImageFont.load_default(size=28))
    img.save(path, format="PNG")
    return path


def _ok_perception() -> MagicMock:
    mock = MagicMock()
    mock.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="err-test",
        interface_description="Checkout screen",
    )
    return mock


def _ok_specialist(name: str) -> MagicMock:
    mock = MagicMock()
    mock.run.return_value = SpecialistAgentResult(
        agent_name=name,
        status="success",
        summary=f"{name} OK",
        findings=[],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    return mock


def _ok_recommendation() -> MagicMock:
    mock = MagicMock()
    mock.consolidate.return_value = SpecialistAgentResult(
        agent_name="recommendation",
        status="success",
        summary="Consolidated available outputs.",
        findings=[],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    return mock


def test_one_specialist_fails_workflow_returns_partial_success(tmp_path: Path) -> None:
    """2 & 8. One specialist hits 429 rate limit; others continue and secret is masked."""
    shot = _create_screenshot(tmp_path / "one_fail.png")
    failing = MagicMock()
    failing.run.side_effect = LLMRateLimitError(
        "Rate limit hit with gsk_super_secret_should_never_leak_999",
        retry_after=9.0,
    )

    agents = {
        "perception": _ok_perception(),
        "visual_design": _ok_specialist("visual_design"),
        "usability": _ok_specialist("usability"),
        "accessibility": failing,
        "ux_heuristics": _ok_specialist("ux_heuristics"),
        "content_architecture": _ok_specialist("content_architecture"),
        "recommendation": _ok_recommendation(),
    }

    result = analyze_screenshot(shot, agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "partial_success"
    assert result["execution_metadata"]["status"] == "completed"
    assert result["execution_metadata"]["agents"]["accessibility"] == "failed"
    assert result["execution_metadata"]["agents"]["recommendation"] == "success"
    assert result["specialist_results"]["accessibility"] is None
    assert len(result["errors"]) == 1
    assert result["errors"][0]["error_code"] == "rate_limit_error"
    assert result["errors"][0]["retry_after"] == 9.0
    assert "gsk_super_secret_should_never_leak_999" not in result["errors"][0]["message"]


def test_multiple_specialists_fail_with_diverse_api_errors(tmp_path: Path) -> None:
    """3, 7 & 8. Multiple specialist failures (invalid output, 413, timeout, auth/network)."""
    shot = _create_screenshot(tmp_path / "multi_fail.png")

    bad_json_agent = MagicMock()
    bad_json_agent.run.side_effect = InvalidLLMResponseError("Malformed JSON from model.")

    too_large_agent = MagicMock()
    too_large_agent.run.side_effect = LLMRequestTooLargeError("Payload too large (413).")

    timeout_agent = MagicMock()
    timeout_agent.run.side_effect = LLMTimeoutError("Request timed out.")

    agents = {
        "perception": _ok_perception(),
        "visual_design": _ok_specialist("visual_design"),
        "usability": bad_json_agent,
        "accessibility": too_large_agent,
        "ux_heuristics": timeout_agent,
        "content_architecture": _ok_specialist("content_architecture"),
        "recommendation": _ok_recommendation(),
    }

    result = analyze_screenshot(shot, agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "partial_success"
    assert result["execution_metadata"]["agents"]["visual_design"] == "success"
    assert result["execution_metadata"]["agents"]["content_architecture"] == "success"
    assert result["execution_metadata"]["agents"]["usability"] == "failed"
    assert result["execution_metadata"]["agents"]["accessibility"] == "failed"
    assert result["execution_metadata"]["agents"]["ux_heuristics"] == "failed"
    codes = {e["error_code"] for e in result["errors"]}
    assert codes == {"invalid_llm_response", "request_too_large", "timeout_error"}


def test_all_specialists_fail_skips_recommendation_and_marks_failed(tmp_path: Path) -> None:
    """3 & 5. When all 5 specialists fail, recommendation is skipped and status is failed."""
    shot = _create_screenshot(tmp_path / "all_fail.png")
    rec_mock = _ok_recommendation()

    def _failing_with(exc: Exception) -> MagicMock:
        m = MagicMock()
        m.run.side_effect = exc
        return m

    agents = {
        "perception": _ok_perception(),
        "visual_design": _failing_with(LLMAuthenticationError("Invalid key")),
        "usability": _failing_with(LLMConnectionError("Network down")),
        "accessibility": _failing_with(LLMRateLimitError("429")),
        "ux_heuristics": _failing_with(LLMTimeoutError("Timeout")),
        "content_architecture": _failing_with(InvalidLLMResponseError("Bad JSON")),
        "recommendation": rec_mock,
    }

    result = analyze_screenshot(shot, agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "failed"
    assert result["execution_metadata"]["agents"]["recommendation"] == "skipped"
    rec_mock.consolidate.assert_not_called()
    assert len(result["errors"]) == 5


def test_perception_failure_and_missing_screenshot_stop_workflow(tmp_path: Path) -> None:
    """4. Perception failure or missing screenshot skips all specialists and stops cleanly."""
    shot = _create_screenshot(tmp_path / "perc_fail.png")
    failing_perc = MagicMock()
    failing_perc.run.side_effect = InvalidLLMResponseError("Perception returned invalid JSON.")

    specialist_mock = _ok_specialist("visual_design")
    rec_mock = _ok_recommendation()

    agents = {
        "perception": failing_perc,
        "visual_design": specialist_mock,
        "usability": _ok_specialist("usability"),
        "accessibility": _ok_specialist("accessibility"),
        "ux_heuristics": _ok_specialist("ux_heuristics"),
        "content_architecture": _ok_specialist("content_architecture"),
        "recommendation": rec_mock,
    }

    result = analyze_screenshot(shot, agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "failed"
    assert result["execution_metadata"]["status"] == "failed"
    assert result["execution_metadata"]["agents"]["perception"] == "failed"
    for name in (*SPECIALIST_AGENT_NAMES, "recommendation"):
        assert result["execution_metadata"]["agents"][name] == "skipped"
    specialist_mock.run.assert_not_called()
    rec_mock.consolidate.assert_not_called()

    # Missing screenshot file path also stops cleanly at perception
    missing_result = analyze_screenshot(
        tmp_path / "nonexistent.png",
        agents=agents,
        settings=_make_settings(tmp_path),
    )
    assert missing_result["status"] == "failed"
    assert missing_result["execution_metadata"]["agents"]["perception"] == "failed"
    assert missing_result["errors"][0]["error_code"] == "image_not_found"


def test_invalid_agent_output_object_recorded_as_error(tmp_path: Path) -> None:
    """7. Verify non-schema return value from a specialist agent is caught cleanly."""
    shot = _create_screenshot(tmp_path / "invalid_obj.png")
    bad_specialist = MagicMock()
    bad_specialist.run.return_value = "invalid-string-output"

    agents = {
        "perception": _ok_perception(),
        "visual_design": bad_specialist,
        "usability": _ok_specialist("usability"),
        "accessibility": _ok_specialist("accessibility"),
        "ux_heuristics": _ok_specialist("ux_heuristics"),
        "content_architecture": _ok_specialist("content_architecture"),
        "recommendation": _ok_recommendation(),
    }

    result = analyze_screenshot(shot, agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "partial_success"
    assert result["execution_metadata"]["agents"]["visual_design"] == "failed"
    assert result["errors"][0]["error_code"] == "invalid_llm_response"
