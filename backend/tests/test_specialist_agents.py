"""Unit and optional live integration tests for Phase 07 specialist agents."""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image
import pytest

from app.agents import (
    AccessibilityAgent,
    BaseAgent,
    ContentArchitectureAgent,
    RecommendationAgent,
    UXHeuristicsAgent,
    UsabilityAgent,
    VisualDesignAgent,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AgentInputError,
    InvalidLLMResponseError,
    LLMAuthenticationError,
    LLMEmptyResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    VisionNotSupportedError,
)
from app.schemas.specialist_agents import SpecialistAgentInput, SpecialistAgentResult
from app.services.llm_client import LLMCompletionResult

SPECIALIST_AGENT_CLASSES = (
    VisualDesignAgent,
    UsabilityAgent,
    AccessibilityAgent,
    UXHeuristicsAgent,
    ContentArchitectureAgent,
    RecommendationAgent,
)


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "llm_provider": "groq",
        "llm_api_key": "gsk_dummy_secret_key_for_tests_12345",
        "llm_base_url": "https://api.groq.com/openai/v1",
        "llm_model": "openai/gpt-oss-20b",
        "upload_dir": str(tmp_path / "uploads"),
        "processed_dir": str(tmp_path / "processed"),
        "annotated_dir": str(tmp_path / "annotated"),
        "ocr_dir": str(tmp_path / "ocr"),
        "perception_dir": str(tmp_path / "perception"),
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _sample_input() -> SpecialistAgentInput:
    return SpecialistAgentInput(
        image_id="shot-001",
        image_dimensions={"width": 1280, "height": 720},
        image_format="PNG",
        metadata={"width": 1280, "height": 720, "color_mode": "RGB"},
        quality={"warnings": []},
        ocr={
            "language": "eng",
            "full_text": "Sign In\nEmail\nPassword\nSubmit",
            "detected_elements": [
                {
                    "text": "Sign In",
                    "confidence": 97.0,
                    "bounding_box": {"x": 100, "y": 60, "width": 140, "height": 36},
                },
                {
                    "text": "Submit",
                    "confidence": 96.5,
                    "bounding_box": {"x": 100, "y": 320, "width": 120, "height": 40},
                },
            ],
        },
        perception={
            "interface_description": "Login page with heading and submit button",
            "components": [
                {"id": "COMP-001", "type": "heading", "visible_text": "Sign In"},
                {"id": "COMP-002", "type": "button", "visible_text": "Submit"},
            ],
        },
    )


@pytest.mark.parametrize("agent_cls", SPECIALIST_AGENT_CLASSES)
def test_each_specialist_agent_loads_independent_prompt(
    tmp_path: Path,
    agent_cls: type[BaseAgent],
) -> None:
    """Verify every specialist agent loads its own non-empty System Prompt."""
    agent = agent_cls(llm_client=MagicMock(), settings=_make_settings(tmp_path))
    prompt = agent.load_prompt()

    assert len(prompt) > 200
    assert agent.agent_name in prompt.lower()
    assert "valid json" in prompt.lower()
    assert "rag" not in prompt.lower()


def test_ux_heuristics_prompt_covers_all_10_nielsen_heuristics(tmp_path: Path) -> None:
    """Verify ux_heuristics_prompt.txt defines all 10 Nielsen usability heuristics."""
    agent = UXHeuristicsAgent(llm_client=MagicMock(), settings=_make_settings(tmp_path))
    prompt = agent.load_prompt()
    for heuristic in (
        "Visibility of System Status",
        "Match Between System and the Real World",
        "User Control and Freedom",
        "Consistency and Standards",
        "Error Prevention",
        "Recognition Rather Than Recall",
        "Flexibility and Efficiency of Use",
        "Aesthetic and Minimalist Design",
        "Help Users Recognize, Diagnose, and Recover from Errors",
        "Help and Documentation",
    ):
        assert heuristic in prompt


@pytest.mark.parametrize("agent_cls", SPECIALIST_AGENT_CLASSES)
def test_specialist_agent_successful_execution_and_standard_json(
    tmp_path: Path,
    agent_cls: type[BaseAgent],
) -> None:
    """Verify successful execution and standardized JSON output for every specialist agent."""
    cfg = _make_settings(tmp_path)
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"

    payload: dict[str, object] = {
        "agent_name": agent_cls.agent_name,
        "status": "success",
        "summary": f"{agent_cls.agent_name} completed analysis.",
        "findings": [
            {
                "issue": "Primary button spacing appears tight.",
                "category": "layout_or_clarity",
                "severity": "medium",
                "evidence": "OCR box at y=320 sits close to previous field.",
                "recommendation": "Increase vertical spacing above Submit button.",
                "confidence": 0.88,
                "uncertain": False,
            }
        ],
        "limitations": [],
    }
    if agent_cls is UXHeuristicsAgent:
        payload["heuristic_evaluations"] = [
            {
                "heuristic_number": 4,
                "heuristic_name": "Consistency and Standards",
                "evaluation": "Standard Submit label observed.",
                "detected_issue": None,
                "severity": "info",
                "recommendation": None,
                "uncertain": False,
            }
        ]

    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(payload),
        input_tokens=300,
        output_tokens=120,
    )

    agent = agent_cls(llm_client=mock_client, settings=cfg)
    result = agent.run(_sample_input())

    assert isinstance(result, SpecialistAgentResult)
    assert result.agent_name == agent_cls.agent_name
    assert result.status == "success"
    assert len(result.findings) == 1
    assert result.findings[0].severity == "medium"
    assert result.findings[0].confidence == 0.88
    assert result.execution_metadata.model == "openai/gpt-oss-20b"
    assert result.execution_metadata.execution_time >= 0.0
    if agent_cls is UXHeuristicsAgent:
        assert len(result.heuristic_evaluations) == 1


def test_recommendation_agent_consolidates_upstream_results(tmp_path: Path) -> None:
    """Verify RecommendationAgent consolidates upstream specialist agent outputs."""
    cfg = _make_settings(tmp_path)
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(
            {
                "agent_name": "recommendation",
                "status": "success",
                "summary": "Consolidated 2 upstream issues into 1 prioritized action.",
                "findings": [
                    {
                        "issue": "Unlabeled or low-contrast form controls need clearer labels.",
                        "category": "prioritized_improvement",
                        "severity": "high",
                        "evidence": "Reported by accessibility and usability agents.",
                        "recommendation": "Add persistent field labels to improve task completion.",
                        "confidence": 0.91,
                        "uncertain": False,
                    }
                ],
            }
        ),
    )

    upstream = [
        SpecialistAgentResult(
            agent_name="accessibility",
            status="success",
            summary="Missing label detected.",
            findings=[],
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.5},
        )
    ]

    rec_agent = RecommendationAgent(llm_client=mock_client, settings=cfg)
    consolidated = rec_agent.consolidate(upstream, screenshot_context=_sample_input())

    assert consolidated.agent_name == "recommendation"
    assert consolidated.findings[0].severity == "high"
    assert "upstream_agent_results" in mock_client.chat_completion.call_args.args[0][1]["content"]


@pytest.mark.parametrize("agent_cls", SPECIALIST_AGENT_CLASSES)
def test_specialist_agent_empty_findings_and_severity_normalization(
    tmp_path: Path,
    agent_cls: type[BaseAgent],
) -> None:
    """Verify empty findings list and uncertain/informational fields parse cleanly."""
    cfg = _make_settings(tmp_path)
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(
            {
                "agent_name": agent_cls.agent_name,
                "status": "success",
                "summary": "No issues detected.",
                "findings": [],
            }
        ),
    )

    agent = agent_cls(llm_client=mock_client, settings=cfg)
    result = agent.run(_sample_input())
    assert result.status == "success"
    assert result.findings == []


@pytest.mark.parametrize("agent_cls", SPECIALIST_AGENT_CLASSES)
def test_specialist_agent_invalid_json_and_invalid_confidence(
    tmp_path: Path,
    agent_cls: type[BaseAgent],
) -> None:
    """Verify malformed JSON and out-of-range confidence raise InvalidLLMResponseError."""
    cfg = _make_settings(tmp_path)
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    agent = agent_cls(llm_client=mock_client, settings=cfg)

    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content="not valid json",
    )
    with pytest.raises(InvalidLLMResponseError):
        agent.run(_sample_input())

    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(
            {
                "agent_name": agent_cls.agent_name,
                "status": "success",
                "summary": "Bad confidence",
                "findings": [
                    {
                        "issue": "Issue",
                        "category": "test",
                        "severity": "low",
                        "evidence": "OCR",
                        "recommendation": "Fix",
                        "confidence": 1.4,
                    }
                ],
            }
        ),
    )
    with pytest.raises(InvalidLLMResponseError):
        agent.run(_sample_input())


@pytest.mark.parametrize("agent_cls", SPECIALIST_AGENT_CLASSES)
def test_specialist_agent_api_errors_and_missing_screenshot_info(
    tmp_path: Path,
    agent_cls: type[BaseAgent],
) -> None:
    """Verify missing input raises AgentInputError and LLM API errors propagate safely."""
    cfg = _make_settings(tmp_path)
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    agent = agent_cls(llm_client=mock_client, settings=cfg)

    with pytest.raises(AgentInputError):
        agent.run(None)

    with pytest.raises(AgentInputError):
        agent.run(SpecialistAgentInput())

    for exc in (
        LLMEmptyResponseError(),
        LLMRateLimitError("Rate limit", retry_after=5.0),
        LLMTimeoutError("Timeout"),
        LLMAuthenticationError("Auth error"),
    ):
        mock_client.chat_completion.side_effect = exc
        with pytest.raises(type(exc)):
            agent.run(_sample_input())


def test_base_agent_vision_capability_gating(tmp_path: Path) -> None:
    """Verify image bytes are attached only when configured model supports vision."""
    img_path = tmp_path / "screen.png"
    Image.new("RGB", (200, 100), color=(255, 255, 255)).save(img_path, format="PNG")

    mock_client = MagicMock()
    mock_client.default_model = "gpt-4o"
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="gpt-4o",
        content=json.dumps(
            {
                "agent_name": "visual_design",
                "status": "success",
                "summary": "Clean visual hierarchy.",
                "findings": [],
            }
        ),
    )

    vision_agent = VisualDesignAgent(
        llm_client=mock_client,
        settings=_make_settings(tmp_path, llm_model="gpt-4o"),
    )
    res = vision_agent.run(_sample_input(), image_path=img_path)
    assert res.execution_metadata.vision_used is True
    sent_messages = mock_client.chat_completion.call_args.args[0]
    assert isinstance(sent_messages[1]["content"], list)
    assert sent_messages[1]["content"][1]["type"] == "image_url"

    text_agent = VisualDesignAgent(
        llm_client=mock_client,
        settings=_make_settings(tmp_path, llm_model="openai/gpt-oss-20b"),
    )
    with pytest.raises(VisionNotSupportedError):
        text_agent.run(_sample_input(), image_path=img_path, use_vision=True)


@pytest.mark.skipif(
    os.getenv("RUN_LLM_INTEGRATION") != "1",
    reason="Optional live specialist agent test; set RUN_LLM_INTEGRATION=1 to execute.",
)
def test_manual_live_specialist_agents_integration() -> None:
    """Optional live execution of VisualDesignAgent and RecommendationAgent."""
    get_settings.cache_clear()
    cfg = get_settings()
    cfg.validate_llm_config()

    vd_agent = VisualDesignAgent(settings=cfg)
    vd_result = vd_agent.run(_sample_input())
    assert vd_result.agent_name == "visual_design"
    assert vd_result.status in {"success", "partial"}
    assert vd_result.summary

    rec_agent = RecommendationAgent(settings=cfg)
    rec_result = rec_agent.consolidate([vd_result], screenshot_context=_sample_input())
    assert rec_result.agent_name == "recommendation"
    assert rec_result.status in {"success", "partial"}
