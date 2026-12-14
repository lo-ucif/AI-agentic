"""Tests for LLM JSON schema validation, Groq json_validate_failed handling, and safe recovery."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
from openai import BadRequestError
import pytest

from app.agents import (
    InterfacePerceptionAgent,
    UXHeuristicsAgent,
    VisualDesignAgent,
)
from app.core.config import Settings
from app.core.exceptions import (
    InvalidLLMResponseError,
    LLMEmptyResponseError,
    LLMJSONValidationError,
)
from app.ocr.ocr_models import OCRExtractionResult
from app.schemas.agent_outputs import (
    build_response_format,
    get_agent_json_schema,
    is_reasoning_model,
    provider_supports_json_schema,
    validate_agent_json_payload,
)
from app.schemas.perception import ImageDimensionsSummary, PerceptionInput
from app.schemas.specialist_agents import SpecialistAgentInput
from app.services.llm_client import LLMClient, LLMCompletionResult


def _settings(provider: str = "groq", model: str = "openai/gpt-oss-20b") -> Settings:
    return Settings(
        llm_provider=provider,
        llm_api_key="gsk_secret_json_test_key_12345678",
        llm_base_url="https://api.groq.com/openai/v1" if provider == "groq" else "https://api.openai.com/v1",
        llm_model=model,
    )


def _sample_specialist_input() -> SpecialistAgentInput:
    return SpecialistAgentInput(
        image_id="shot-json-1",
        image_dimensions={"width": 1280, "height": 720},
        image_format="PNG",
        perception={
            "interface_description": "Login form",
            "components": [{"id": "c1", "type": "button", "label": "Login"}],
        },
    )


def _sample_perception_input() -> PerceptionInput:
    return PerceptionInput(
        image_id="shot-json-1",
        image_dimensions=ImageDimensionsSummary(width=1280, height=720),
        image_format="PNG",
        metadata={"width": 1280, "height": 720, "format": "PNG"},
        ocr=OCRExtractionResult(
            image_id="shot-json-1",
            status="success",
            language="eng",
            psm=6,
            processing_time_ms=5,
            image_dimensions={"width": 1280, "height": 720},
            total_detected_words=1,
            full_text="Login",
            detected_elements=[
                {"text": "Login", "confidence": 95.0, "bounding_box": {"x": 20, "y": 40, "width": 80, "height": 30}}
            ],
        ),
    )


def _make_groq_400_bad_request(failed_generation: str, code: str = "json_validate_failed") -> BadRequestError:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    payload = {
        "error": {
            "message": "Failed to validate JSON. Please adjust your prompt. See 'failed_generation' for more details.",
            "type": "invalid_request_error",
            "code": code,
            "failed_generation": failed_generation,
        }
    }
    resp = httpx.Response(status_code=400, json=payload, request=req)
    return BadRequestError(
        message="Error code: 400 - Failed to validate JSON. Please adjust your prompt.",
        response=resp,
        body=payload,
    )


def test_provider_compatibility_and_reasoning_detection() -> None:
    """json_schema mode and reasoning_effort are enabled only for compatible provider+model pairs."""
    assert is_reasoning_model("openai/gpt-oss-20b") is True
    assert is_reasoning_model("llama-3.3-70b-versatile") is False

    assert provider_supports_json_schema("groq", "openai/gpt-oss-20b") is False
    assert provider_supports_json_schema("openai", "gpt-4o") is True

    groq_fmt = build_response_format("groq", "openai/gpt-oss-20b", "ux_heuristics")
    assert groq_fmt == {"type": "json_object"}

    openai_fmt = build_response_format("openai", "gpt-4o", "ux_heuristics")
    assert openai_fmt is not None and openai_fmt["type"] == "json_schema"
    assert "heuristic_evaluations" in get_agent_json_schema("ux_heuristics")["properties"]


@pytest.mark.parametrize(
    "bad_payload",
    [
        # Missing required summary
        {"agent_name": "visual_design", "status": "success", "findings": []},
        # Wrong data type for findings
        {"agent_name": "visual_design", "status": "success", "summary": "ok", "findings": "none"},
        # Invalid status enum
        {"agent_name": "visual_design", "status": "unknown_status", "summary": "ok", "findings": []},
        # Invalid severity enum
        {
            "agent_name": "visual_design",
            "status": "success",
            "summary": "ok",
            "findings": [
                {
                    "issue": "Tiny text",
                    "category": "typography",
                    "severity": "urgent_p0",
                    "evidence": "OCR",
                    "recommendation": "Increase size",
                    "confidence": 0.8,
                }
            ],
        },
        # Boolean confidence rejected (incorrect type)
        {
            "agent_name": "visual_design",
            "status": "success",
            "summary": "ok",
            "findings": [
                {
                    "issue": "Tiny text",
                    "category": "typography",
                    "severity": "low",
                    "evidence": "OCR",
                    "recommendation": "Increase size",
                    "confidence": True,
                }
            ],
        },
        # Missing issue field in finding
        {
            "agent_name": "visual_design",
            "status": "success",
            "summary": "ok",
            "findings": [
                {
                    "category": "typography",
                    "severity": "low",
                    "evidence": "OCR",
                    "recommendation": "Increase size",
                    "confidence": 0.8,
                }
            ],
        },
    ],
)
def test_validate_agent_json_payload_rejects_schema_violations(bad_payload: dict) -> None:
    """Schema validator rejects missing required fields, bad data types, and invalid enums."""
    with pytest.raises(InvalidLLMResponseError):
        validate_agent_json_payload("visual_design", bad_payload)


def test_llm_client_captures_groq_400_json_validate_failed_safely() -> None:
    """LLMClient raises LLMJSONValidationError with sanitized failed_generation on Groq 400."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.side_effect = _make_groq_400_bad_request(
        '{"agent_name": "ux_heuristics", "summary": "Leaked gsk_secret_json_test_key_12345678 truncated'
    )
    client = LLMClient(settings=_settings(), client=mock_sdk, agent_name="ux_heuristics")

    with pytest.raises(LLMJSONValidationError) as exc_info:
        client.chat_completion(
            [{"role": "user", "content": "Evaluate"}],
            response_format={"type": "json_object"},
            reasoning_effort="low",
        )

    err = exc_info.value
    assert err.error_code == "json_validate_failed"
    assert err.failed_generation is not None
    assert "gsk_secret_" not in err.failed_generation
    assert "[REDACTED]" in err.failed_generation
    # Confirm reasoning_effort='low' was sent for gpt-oss reasoning model
    assert mock_sdk.chat.completions.create.call_args.kwargs["reasoning_effort"] == "low"


def test_ux_heuristics_recovers_from_groq_400_truncation_with_boosted_budget() -> None:
    """When Groq 400 json_validate_failed occurs from truncated generation, agent retries safely and validates."""
    calls: list[dict] = []
    valid_payload = json.dumps(
        {
            "agent_name": "ux_heuristics",
            "status": "success",
            "summary": "All 10 heuristics evaluated cleanly.",
            "heuristic_evaluations": [
                {
                    "heuristic_number": 1,
                    "heuristic_name": "Visibility of System Status",
                    "evaluation": "Static login view has no active status cue.",
                    "detected_issue": None,
                    "severity": "info",
                    "recommendation": None,
                    "uncertain": True,
                }
            ],
            "findings": [],
            "limitations": [],
        }
    )

    class RecoveringClient:
        default_model = "openai/gpt-oss-20b"

        def chat_completion(self, messages, **kwargs):
            calls.append({"messages": messages, **kwargs})
            if len(calls) == 1:
                raise LLMJSONValidationError(
                    "LLM provider rejected structured JSON (json_validate_failed): Failed to validate JSON.",
                    failed_generation='{"agent_name": "ux_heuristics", "status": "suc',
                    agent_name="ux_heuristics",
                )
            return LLMCompletionResult(
                model="openai/gpt-oss-20b",
                content=valid_payload,
                input_tokens=400,
                output_tokens=350,
                finish_reason="stop",
            )

    agent = UXHeuristicsAgent(llm_client=RecoveringClient(), settings=_settings())  # type: ignore[arg-type]
    result = agent.run(_sample_specialist_input())

    assert result.status == "success"
    assert len(calls) == 2
    assert calls[1]["max_tokens"] > calls[0]["max_tokens"]
    assert "response_format" not in calls[1]
    assert "CORRECTION REQUIRED" in calls[1]["messages"][-1]["content"]


def test_truncated_completion_triggers_retry_and_never_fabricates_findings() -> None:
    """Truncated JSON responses trigger controlled recovery; unrecoverable truncation fails cleanly."""
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content='{"agent_name": "visual_design", "status": "success", "findings": [{"issue": "Trunc',
        finish_reason="length",
    )

    agent = VisualDesignAgent(llm_client=mock_client, settings=_settings())
    with pytest.raises(InvalidLLMResponseError):
        agent.run(_sample_specialist_input())

    # Bounded recovery attempts (1 initial + max 2 repair retries = 3 calls max)
    assert mock_client.chat_completion.call_count <= 3


def test_perception_agent_recovers_valid_fenced_failed_generation_and_handles_empty() -> None:
    """Perception recovers complete valid JSON from sanitized failed_generation and rejects empty output."""
    valid_perc = json.dumps(
        {
            "agent_name": "perception",
            "status": "success",
            "summary": "Login UI",
            "interface_description": "Login form with button.",
            "interface_regions": [],
            "components": [],
        }
    )

    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    mock_client.chat_completion.side_effect = LLMJSONValidationError(
        "Failed to validate JSON",
        failed_generation=f"```json\n{valid_perc}\n```",
        agent_name="perception",
    )

    agent = InterfacePerceptionAgent(llm_client=mock_client, settings=_settings())
    res = agent.run(_sample_perception_input())
    assert res.status == "success"
    assert res.interface_description == "Login form with button."
    # Recovered directly from complete valid failed_generation without extra call
    assert mock_client.chat_completion.call_count == 1

    mock_client.chat_completion.side_effect = LLMEmptyResponseError()
    with pytest.raises(LLMEmptyResponseError):
        agent.run(_sample_perception_input())
