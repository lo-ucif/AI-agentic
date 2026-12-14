"""Phase Optimization tests: API Key Isolation, Context Controller, OCR Optimizer, Rate Limits, and Telemetry."""

import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.agents.visual_design_agent import VisualDesignAgent
from app.core.config import Settings
from app.core.exceptions import (
    LLMConfigurationError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
)
from app.main import app
from app.ocr.ocr_optimizer import classify_ocr_element_role, optimize_ocr_result
from app.orchestration.graph import analyze_screenshot
from app.schemas.specialist_agents import SpecialistAgentInput
from app.services.agent_credentials import ALL_AI_AGENTS, AgentCredentialManager
from app.services.context_controller import AgentContextController
from app.services.llm_client import LLMClient, LLMCompletionResult
from app.services.rate_limit_manager import RateLimitManager


def _make_settings_with_distinct_keys() -> Settings:
    return Settings(
        llm_provider="groq",
        llm_api_key="gsk_fallback_secret_value_should_never_leak",
        llm_base_url="https://api.groq.com/openai/v1",
        llm_model="llama-3.3-70b-versatile",
        agent_configs={
            agent: {
                "api_key": f"gsk_secret_{agent}_key_987654321",
                "provider": "groq",
                "base_url": "https://api.groq.com/openai/v1",
                "model": "llama-3.3-70b-versatile",
            }
            for agent in ALL_AI_AGENTS
        },
    )


def test_per_agent_api_key_isolation_and_public_redaction() -> None:
    """Each agent resolves its dedicated key, cannot read others' keys, and redacts public output."""
    settings = _make_settings_with_distinct_keys()
    manager = AgentCredentialManager(settings)

    fingerprints: dict[str, str] = {}
    for agent in ALL_AI_AGENTS:
        accessor = manager.get_scoped_accessor(agent)
        cred = accessor.get()
        assert cred.has_dedicated_key is True
        assert cred.get_api_key() == f"gsk_secret_{agent}_key_987654321"
        fingerprints[agent] = cred.key_fingerprint

        for other in ALL_AI_AGENTS:
            if other != agent:
                with pytest.raises(LLMConfigurationError, match="Access denied"):
                    accessor.get(other)

    assert len(set(fingerprints.values())) == len(ALL_AI_AGENTS)

    statuses = manager.get_public_statuses()
    assert len(statuses) == len(ALL_AI_AGENTS)
    serialized = json.dumps(statuses)
    assert "gsk_secret_" not in serialized
    assert "gsk_fallback_" not in serialized
    for item in statuses:
        assert item["api_key_configured"] is True
        assert item["has_dedicated_key"] is True
        assert len(item["key_group"]) == 12


def test_system_agents_status_endpoint_exposes_no_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/system/agents-status returns all 7 agents without leaking any raw API key."""
    settings = _make_settings_with_distinct_keys()
    monkeypatch.setattr("app.api.routes.analyses.get_settings", lambda: settings)

    with TestClient(app) as client:
        resp = client.get("/api/system/agents-status")

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["total_agents"] == len(ALL_AI_AGENTS)
    assert body["dedicated_keys_count"] == len(ALL_AI_AGENTS)
    raw_text = resp.text
    assert "gsk_secret_" not in raw_text
    assert "gsk_fallback_" not in raw_text


def test_ocr_optimizer_deduplication_noise_removal_and_role_classification() -> None:
    """Local OCR optimization removes symbols/dups, classifies UI roles, and enforces limits."""
    raw_ocr = {
        "image_dimensions": {"width": 1280, "height": 800},
        "full_text": "Login\nLogin\nEmail\n|||\n...\nError: invalid password\nDashboard",
        "detected_elements": [
            {"text": "|||", "confidence": 40.0, "bounding_box": {"x": 5, "y": 5, "width": 10, "height": 10}},
            {"text": "Login", "confidence": 82.0, "bounding_box": {"x": 100, "y": 400, "width": 80, "height": 30}},
            {"text": "Login", "confidence": 96.5, "bounding_box": {"x": 100, "y": 400, "width": 80, "height": 30}},
            {"text": "Email", "confidence": 95.0, "bounding_box": {"x": 100, "y": 250, "width": 60, "height": 20}},
            {
                "text": "Error: invalid password",
                "confidence": 93.0,
                "bounding_box": {"x": 100, "y": 300, "width": 200, "height": 22},
            },
            {"text": "Dashboard", "confidence": 94.0, "bounding_box": {"x": 30, "y": 40, "width": 110, "height": 24}},
            {"text": "Welcome Back", "confidence": 97.0, "bounding_box": {"x": 100, "y": 60, "width": 240, "height": 42}},
        ],
    }

    assert classify_ocr_element_role("Sign In", None, 800) == "button_or_cta"
    assert classify_ocr_element_role("Email", None, 800) == "form_label"
    assert classify_ocr_element_role("Error: invalid password", None, 800) == "error_or_status"

    optimized = optimize_ocr_result(raw_ocr, max_elements=10, max_text_chars=500)
    texts = [el["text"] for el in optimized["elements"]]
    assert "|||" not in texts
    assert texts.count("Login") == 1
    login_el = next(el for el in optimized["elements"] if el["text"] == "Login")
    assert login_el["confidence"] == 96.5
    assert login_el["role"] == "button_or_cta"
    assert next(el for el in optimized["elements"] if el["text"] == "Email")["role"] == "form_label"
    assert next(el for el in optimized["elements"] if el["text"] == "Dashboard")["role"] == "navigation"

    metrics = optimized["metrics"]
    assert metrics["original_element_count"] == 7
    assert metrics["removed_duplicates"] >= 1
    assert metrics["removed_noise"] >= 1


def test_context_controller_strict_role_isolation_and_shrink_levels() -> None:
    """Context controller restricts each agent to strictly needed fields and shrinks cleanly."""
    controller = AgentContextController(max_ocr_elements=50, max_ocr_chars=2500)
    raw_ocr = {
        "image_dimensions": {"width": 1440, "height": 900},
        "full_text": "Welcome\nHome\nEmail\nSubmit\nError: invalid\nLong descriptive footer text",
        "detected_elements": [
            {"text": "Welcome", "confidence": 98.0, "bounding_box": {"x": 40, "y": 40, "width": 220, "height": 48}},
            {"text": "Home", "confidence": 95.0, "bounding_box": {"x": 40, "y": 20, "width": 70, "height": 22}},
            {"text": "Email", "confidence": 94.0, "bounding_box": {"x": 40, "y": 200, "width": 70, "height": 20}},
            {"text": "Submit", "confidence": 97.0, "bounding_box": {"x": 40, "y": 350, "width": 90, "height": 34}},
            {"text": "Error: invalid", "confidence": 91.0, "bounding_box": {"x": 40, "y": 300, "width": 140, "height": 22}},
            {
                "text": "Copyright 2026 Company Footer Legal Terms",
                "confidence": 90.0,
                "bounding_box": {"x": 40, "y": 820, "width": 400, "height": 18},
            },
        ],
    }
    perception = {
        "interface_description": "A clean login form with header navigation.",
        "interface_regions": [{"name": "Header", "description": "Top nav", "bounding_box": {"x": 0, "y": 0, "width": 1440, "height": 70}}],
        "components": [
            {"id": "c1", "type": "heading", "label": "Welcome", "bounding_box": {"x": 40, "y": 40, "width": 220, "height": 48}},
            {"id": "c2", "type": "button", "label": "Submit", "bounding_box": {"x": 40, "y": 350, "width": 90, "height": 34}},
            {"id": "c3", "type": "paragraph", "label": "Legal Terms", "bounding_box": {"x": 40, "y": 820, "width": 400, "height": 18}},
            {"id": "c4", "type": "container", "label": "Wrapper", "bounding_box": {"x": 0, "y": 0, "width": 1440, "height": 900}},
        ],
    }
    quality = {
        "brightness": {"level": "normal"},
        "contrast": {"level": "adequate"},
        "blur": {"level": "sharp"},
        "warnings": [],
    }

    # Usability does NOT receive pixel visual_quality or paragraph components / unrelated OCR roles
    usability_ctx = controller.build_context(
        "usability",
        image_id="img-1",
        image_dimensions={"width": 1440, "height": 900},
        quality=quality,
        ocr=raw_ocr,
        perception=perception,
    )
    assert "visual_quality" not in usability_ctx.payload
    usability_ocr_roles = {el["role"] for el in usability_ctx.payload.get("ocr_elements", [])}
    assert usability_ocr_roles <= {"navigation", "button_or_cta", "error_or_status"}
    usability_comp_types = {c["type"] for c in usability_ctx.payload.get("components", [])}
    assert "paragraph" not in usability_comp_types

    # Visual design DOES receive visual_quality, and restricts OCR roles to heading / button_or_cta
    visual_ctx = controller.build_context(
        "visual_design",
        image_id="img-1",
        image_dimensions={"width": 1440, "height": 900},
        quality=quality,
        ocr=raw_ocr,
        perception=perception,
    )
    assert "visual_quality" in visual_ctx.payload
    visual_ocr_roles = {el["role"] for el in visual_ctx.payload.get("ocr_elements", [])}
    assert visual_ocr_roles <= {"heading", "button_or_cta"}

    # Recommendation receives compact deduplicated upstream findings, NEVER raw OCR or pixel quality
    rec_ctx = controller.build_context(
        "recommendation",
        image_id="img-1",
        quality=quality,
        ocr=raw_ocr,
        perception=perception,
        extra_context={
            "upstream_agent_results": [
                {
                    "agent_name": "visual_design",
                    "findings": [
                        {"issue": "Low contrast CTA", "category": "contrast", "severity": "high", "confidence": 0.9, "recommendation": "Darken text"},
                        {"issue": "Low contrast CTA", "category": "contrast", "severity": "high", "confidence": 0.9, "recommendation": "Darken text"},
                    ],
                }
            ]
        },
    )
    assert "ocr_elements" not in rec_ctx.payload
    assert "visual_quality" not in rec_ctx.payload
    assert len(rec_ctx.payload["upstream_agent_results"]) == 1
    assert rec_ctx.removed_duplicates == 1

    # Shrink level 2 reduces serialized size vs shrink level 0
    ctx_0 = controller.build_context("visual_design", image_id="img-1", quality=quality, ocr=raw_ocr, perception=perception, shrink_level=0)
    ctx_2 = controller.build_context("visual_design", image_id="img-1", quality=quality, ocr=raw_ocr, perception=perception, shrink_level=2)
    assert len(ctx_2.serialized_json) < len(ctx_0.serialized_json)


def test_rate_limit_manager_429_backoff_and_independent_key_execution() -> None:
    """429 retries respect Retry-After backoff on key A without blocking key B."""
    rl = RateLimitManager(max_concurrent_per_key=1, max_retries=2, base_backoff_s=0.05, max_backoff_s=0.5)
    sleep_calls: list[float] = []
    attempts_a = 0

    def key_a_call() -> str:
        nonlocal attempts_a
        attempts_a += 1
        if attempts_a < 2:
            raise LLMRateLimitError("Rate limit hit", retry_after=0.05)
        return "ok-a"

    res_a = rl.execute("visual_design", "key_fp_a", key_a_call, sleep_fn=sleep_calls.append)
    assert res_a == "ok-a"
    assert attempts_a == 2
    assert len(sleep_calls) >= 1
    assert sleep_calls[0] >= 0.05

    # Set a long future cooldown on key_fp_a and confirm key_fp_b still executes immediately
    with rl._lock:
        rl._get_bucket("key_fp_a").cooldown_until = time.monotonic() + 30.0

    start = time.monotonic()
    res_b = rl.execute("usability", "key_fp_b", lambda: "ok-b", sleep_fn=time.sleep)
    elapsed = time.monotonic() - start
    assert res_b == "ok-b"
    assert elapsed < 0.25

    snap = rl.get_monitoring_snapshot()
    assert snap["rate_limits"]["total_http_429"] == 1
    assert snap["rate_limits"]["total_retries"] == 1


def test_http_413_shrink_and_retry_never_retries_unchanged_payload() -> None:
    """BaseAgent responds to HTTP 413 by shrinking payload before retrying, never sending an identical body."""
    seen_prompts: list[str] = []

    class ShrinkFakeClient:
        agent_name = "visual_design"
        default_model = "fake-model"

        def get_model_name(self) -> str:
            return "fake-model"

        def supports_vision(self) -> bool:
            return False

        def chat_completion(self, messages, **kwargs):
            user_content = messages[-1]["content"]
            seen_prompts.append(user_content)
            if len(seen_prompts) == 1:
                raise LLMRequestTooLargeError("Payload too large (413)")
            return LLMCompletionResult(
                model="fake-model",
                content=json.dumps(
                    {
                        "agent_name": "visual_design",
                        "status": "success",
                        "summary": "Compact retry succeeded",
                        "findings": [],
                    }
                ),
                input_tokens=180,
                output_tokens=45,
            )

    rl = RateLimitManager(max_concurrent_per_key=2, max_retries=2)
    agent = VisualDesignAgent(
        llm_client=ShrinkFakeClient(),  # type: ignore[arg-type]
        settings=_make_settings_with_distinct_keys(),
        rate_limit_manager=rl,
    )
    large_ocr = {
        "image_dimensions": {"width": 1200, "height": 800},
        "full_text": "\n".join(f"Submit {i}" for i in range(40)),
        "detected_elements": [
            {"text": f"Submit {i}", "confidence": 95.0, "bounding_box": {"x": 10, "y": i * 20, "width": 100, "height": 30}}
            for i in range(40)
        ],
    }
    agent_input = SpecialistAgentInput(
        image_id="img-413",
        image_dimensions={"width": 1200, "height": 800},
        ocr=large_ocr,
        perception={
            "interface_description": "Complex dashboard",
            "interface_regions": [{"name": f"Region {i}", "description": "Long description " * 10} for i in range(10)],
            "components": [
                {"id": f"c{i}", "type": "button", "label": f"Submit {i}", "bounding_box": {"x": 1, "y": i, "width": 80, "height": 30}}
                for i in range(30)
            ],
        },
    )

    result = agent.run(agent_input)
    assert result.status == "success"
    assert len(seen_prompts) == 2
    assert len(seen_prompts[1]) < len(seen_prompts[0])
    snap = rl.get_monitoring_snapshot()
    assert snap["rate_limits"]["total_http_413"] >= 1
    assert snap["rate_limits"]["total_retries"] >= 1


def test_full_workflow_emits_optimization_metrics_without_leaking_keys(tmp_path) -> None:
    """analyze_screenshot populates optimization_metrics (agents, token_usage, rate_limits, context_controller, ocr_metrics)."""
    from app.ocr.ocr_models import OCRExtractionResult

    img_path = tmp_path / "ui.png"
    Image.new("RGB", (400, 300), color=(240, 240, 240)).save(img_path)

    def _mock_chat(self, messages, **kwargs):
        agent_name = self._agent_name or "perception"
        if agent_name == "perception":
            payload = {
                "agent_name": "perception",
                "status": "success",
                "image_id": "img-opt",
                "interface_description": "Login form",
                "interface_regions": [{"name": "Form", "description": "Main login"}],
                "components": [{"id": "btn-1", "type": "button", "label": "Login", "visible_text": "Login"}],
                "uncertain_observations": [],
                "limitations": [],
            }
        else:
            payload = {
                "agent_name": agent_name,
                "status": "success",
                "summary": f"{agent_name} completed cleanly",
                "findings": [
                    {
                        "issue": f"{agent_name} observation",
                        "category": "general",
                        "severity": "low",
                        "evidence": "Screenshot shows compact form",
                        "recommendation": "Keep spacing uniform",
                        "confidence": 0.85,
                    }
                ],
            }
        return LLMCompletionResult(
            model="mock-model",
            content=json.dumps(payload),
            input_tokens=110,
            output_tokens=40,
        )

    mock_ocr = OCRExtractionResult(
        image_id="img-opt",
        status="success",
        language="eng",
        psm=6,
        processing_time_ms=2,
        image_dimensions={"width": 400, "height": 300},
        total_detected_words=2,
        full_text="Login\nLogin",
        detected_elements=[
            {"text": "Login", "confidence": 95.0, "bounding_box": {"x": 20, "y": 40, "width": 80, "height": 30}},
            {"text": "Login", "confidence": 80.0, "bounding_box": {"x": 20, "y": 40, "width": 80, "height": 30}},
        ],
    )

    settings = _make_settings_with_distinct_keys()
    with (
        patch("app.orchestration.nodes.get_settings", return_value=settings),
        patch("app.orchestration.nodes.extract_text", return_value=mock_ocr),
        patch.object(LLMClient, "chat_completion", autospec=True, side_effect=_mock_chat),
    ):
        result = analyze_screenshot(
            screenshot_path=str(img_path),
            image_id="img-opt",
        )

    assert result["status"] == "success"
    opt = result["execution_metadata"]["optimization_metrics"]
    assert len(opt["agents"]) == len(ALL_AI_AGENTS)
    assert opt["token_usage"]["total_tokens"] > 0
    assert opt["ocr_metrics"]["removed_duplicates"] == 1
    assert len(opt["context_controller"]) >= len(ALL_AI_AGENTS)
    assert "gsk_secret_" not in json.dumps(result)
