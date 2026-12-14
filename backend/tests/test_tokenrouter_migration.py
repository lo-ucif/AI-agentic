"""Tests for TokenRouter migration, credential isolation, error handling, and LangGraph workflow."""

import json
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import httpx
from openai import (
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)
from PIL import Image
import pytest

from app.agents import (
    AccessibilityAgent,
    ContentArchitectureAgent,
    InterfacePerceptionAgent,
    RecommendationAgent,
    UXHeuristicsAgent,
    UsabilityAgent,
    VisualDesignAgent,
)
from app.core.config import DEFAULT_TOKENROUTER_BASE_URL, Settings
from app.core.exceptions import (
    LLMAuthenticationError,
    LLMEmptyResponseError,
    LLMInvalidModelError,
    LLMJSONValidationError,
    LLMQuotaExceededError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTimeoutError,
)
from app.main import app
from app.ocr.ocr_models import OCRExtractionResult
from app.orchestration.graph import analyze_screenshot
from app.schemas.perception import ImageDimensionsSummary, PerceptionInput
from app.schemas.specialist_agents import SpecialistAgentInput
from app.services.agent_credentials import ALL_AI_AGENTS, AgentCredentialManager
from app.services.llm_client import LLMClient, LLMCompletionResult
from app.services.llm_service import LLMService
from app.services.rate_limit_manager import RateLimitManager


def _tokenrouter_settings(*, include_agent_keys: bool = True) -> Settings:
    agent_configs = {}
    if include_agent_keys:
        agent_configs = {
            agent: {
                "api_key": f"tr-secret-{agent}-dedicated-key-999999",
                "provider": "tokenrouter",
                "base_url": DEFAULT_TOKENROUTER_BASE_URL,
                "model": "openai/gpt-oss-20b",
            }
            for agent in ALL_AI_AGENTS
        }
    return Settings(
        llm_provider="tokenrouter",
        llm_api_key="tr-secret-general-fallback-key-111111",
        llm_base_url=DEFAULT_TOKENROUTER_BASE_URL,
        llm_model="openai/gpt-oss-20b",
        llm_temperature=0.2,
        llm_max_tokens=2000,
        llm_timeout=60.0,
        agent_configs=agent_configs,
    )


def test_tokenrouter_config_resolution_and_agent_key_isolation() -> None:
    """Every agent uses its dedicated TokenRouter API key and endpoint; general key never overrides it."""
    settings = Settings(
        llm_provider="tokenrouter",
        llm_api_key="tr-secret-general-fallback-key-111111",
        llm_base_url="",  # resolves default https://api.tokenrouter.com/v1
        llm_model="openai/gpt-oss-20b",
        agent_configs={
            agent: {"api_key": f"tr-secret-{agent}-dedicated-key-999999"}
            for agent in ALL_AI_AGENTS
        },
    )
    assert settings.resolve_llm_base_url() == "https://api.tokenrouter.com/v1"
    settings.validate_llm_config()

    manager = AgentCredentialManager(settings)
    seen_keys: set[str] = set()
    for agent_name in ALL_AI_AGENTS:
        cred = manager.get_agent_config(agent_name)
        assert cred.provider == "tokenrouter"
        assert cred.base_url == "https://api.tokenrouter.com/v1"
        assert "groq" not in cred.base_url.lower()
        assert cred.has_dedicated_key is True
        assert cred.get_api_key() == f"tr-secret-{agent_name}-dedicated-key-999999"
        assert cred.get_api_key() != settings.get_llm_api_key()
        seen_keys.add(cred.get_api_key())

        with patch("app.services.llm_client.OpenAI") as mock_openai:
            client = LLMClient(settings=settings, agent_name=agent_name)
            assert client.provider == "tokenrouter"
            assert client.base_url == "https://api.tokenrouter.com/v1"
            mock_openai.assert_called_once()
            kwargs = mock_openai.call_args.kwargs
            assert kwargs["api_key"] == f"tr-secret-{agent_name}-dedicated-key-999999"
            assert kwargs["base_url"] == "https://api.tokenrouter.com/v1"

    assert len(seen_keys) == len(ALL_AI_AGENTS)

    # General LLMService still uses general key cleanly
    with patch("app.services.llm_client.OpenAI") as mock_openai_general:
        general_client = LLMClient(settings=settings)
        assert mock_openai_general.call_args.kwargs["api_key"] == settings.get_llm_api_key()
        assert general_client.base_url == "https://api.tokenrouter.com/v1"


def test_tokenrouter_status_endpoint_and_llm_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/system/agents-status & /api/v1/llm/status report tokenrouter cleanly without secrets."""
    settings = _tokenrouter_settings()
    monkeypatch.setattr("app.api.routes.analyses.get_settings", lambda: settings)
    from app.core.config import get_settings

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with TestClient(app) as client:
            sys_resp = client.get("/api/system/agents-status")
            assert sys_resp.status_code == 200
            sys_body = sys_resp.json()
            assert sys_body["total_agents"] == 7
            assert sys_body["dedicated_keys_count"] == 7
            assert all(a["provider"] == "tokenrouter" for a in sys_body["agents"])
            assert "tr-secret-" not in sys_resp.text

            llm_resp = client.get("/api/v1/llm/status")
            assert llm_resp.status_code == 200
            llm_body = llm_resp.json()
            assert llm_body["provider"] == "tokenrouter"
            assert llm_body["base_url"] == "https://api.tokenrouter.com/v1"
            assert "tr-secret-" not in llm_resp.text
    finally:
        app.dependency_overrides.clear()


def test_tokenrouter_error_handling_matrix() -> None:
    """Verify auth, invalid key, 400, 413, 429, empty, model availability, and timeout errors."""
    settings = _tokenrouter_settings()
    req = httpx.Request("POST", "https://api.tokenrouter.com/v1/chat/completions")

    def _run_with_sdk_error(exc: Exception):
        mock_sdk = MagicMock()
        mock_sdk.chat.completions.create.side_effect = exc
        client = LLMClient(settings=settings, client=mock_sdk, agent_name="visual_design")
        return client.chat_completion([{"role": "user", "content": "Analyze"}]), mock_sdk

    # 1. Authentication error (401)
    auth_resp = httpx.Response(401, json={"error": {"message": "Unauthorized tr-secret-leak"}}, request=req)
    with pytest.raises(LLMAuthenticationError) as e_auth:
        _run_with_sdk_error(AuthenticationError("Unauthorized", response=auth_resp, body=None))
    assert "tr-secret-" not in e_auth.value.message

    # 1b. HTTP 403 TokenRouter insufficient_user_quota (must NOT misreport as auth failure)
    quota_resp = httpx.Response(
        403,
        json={
            "error": {"message": "Forbidden.", "type": "api_error", "code": "insufficient_user_quota"},
            "message": "Your account quota is running low ($0.00), Please recharge to continue.",
        },
        request=req,
    )
    with pytest.raises(LLMQuotaExceededError) as e_quota:
        _run_with_sdk_error(PermissionDeniedError("Forbidden", response=quota_resp, body=None))
    assert e_quota.value.error_code == "insufficient_user_quota"
    assert "recharge" in e_quota.value.message.lower()

    # 2. Invalid API key reported via 400
    bad_key_resp = httpx.Response(400, json={"error": {"message": "Invalid API key provided"}}, request=req)
    with pytest.raises(LLMAuthenticationError):
        _run_with_sdk_error(BadRequestError("Invalid API key provided", response=bad_key_resp, body=None))

    # 3. HTTP 400 JSON validation rejection
    bad_json_resp = httpx.Response(
        400,
        json={"error": {"message": "Failed to validate JSON", "code": "json_validate_failed", "failed_generation": "{"}},
        request=req,
    )
    with pytest.raises(LLMJSONValidationError):
        _run_with_sdk_error(BadRequestError("Failed to validate JSON", response=bad_json_resp, body=None))

    # 4. HTTP 413 payload too large
    resp_413 = httpx.Response(413, json={"error": {"message": "Request too large"}}, request=req)
    with pytest.raises(LLMRequestTooLargeError):
        _run_with_sdk_error(BadRequestError("Request too large", response=resp_413, body=None))

    # 5. HTTP 429 rate limit
    resp_429 = httpx.Response(
        429,
        headers={"Retry-After": "4"},
        json={"error": {"message": "Rate limit exceeded"}},
        request=req,
    )
    with pytest.raises(LLMRateLimitError) as e_429:
        _run_with_sdk_error(RateLimitError("Rate limit exceeded", response=resp_429, body=None))
    assert e_429.value.retry_after == 4.0

    # 6. Model availability (404) — no retry
    resp_404 = httpx.Response(404, json={"error": {"message": "Model not found"}}, request=req)
    with pytest.raises(LLMInvalidModelError):
        _run_with_sdk_error(NotFoundError("Model not found", response=resp_404, body=None))

    # 7. Timeout error
    with pytest.raises(LLMTimeoutError):
        _run_with_sdk_error(APITimeoutError(request=req))

    # 8. Empty response
    mock_empty = MagicMock()
    mock_empty.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(content="   "), finish_reason="stop")]
    )
    empty_client = LLMClient(settings=settings, client=mock_empty, agent_name="visual_design")
    with pytest.raises(LLMEmptyResponseError):
        empty_client.chat_completion([{"role": "user", "content": "Analyze"}])

    # Confirm non-retryable errors do NOT get retried by RateLimitManager
    rl = RateLimitManager(max_concurrent_per_key=2, max_retries=2, base_backoff_s=0.01)
    call_count = 0

    def _fail_auth() -> str:
        nonlocal call_count
        call_count += 1
        raise LLMAuthenticationError("Unauthorized")

    with pytest.raises(LLMAuthenticationError):
        rl.execute("visual_design", "fp-auth", _fail_auth, sleep_fn=lambda _: None)
    assert call_count == 1


def test_all_seven_agents_and_full_langgraph_workflow_on_tokenrouter(tmp_path) -> None:
    """Test all 7 agents independently and complete LangGraph workflow with TokenRouter."""
    settings = _tokenrouter_settings()
    img_path = tmp_path / "shot.png"
    Image.new("RGB", (640, 480), color=(250, 250, 250)).save(img_path)

    p_input = PerceptionInput(
        image_id="tr-img-1",
        image_dimensions=ImageDimensionsSummary(width=640, height=480),
        image_format="PNG",
        metadata={"width": 640, "height": 480, "format": "PNG"},
        ocr=OCRExtractionResult(
            image_id="tr-img-1",
            status="success",
            language="eng",
            psm=6,
            processing_time_ms=2,
            image_dimensions={"width": 640, "height": 480},
            total_detected_words=1,
            full_text="Sign In",
            detected_elements=[
                {"text": "Sign In", "confidence": 96.0, "bounding_box": {"x": 40, "y": 50, "width": 100, "height": 32}}
            ],
        ),
    )

    def _mock_chat(self, messages, **kwargs):
        agent_name = self._agent_name or "perception"
        assert self.provider == "tokenrouter"
        assert self.base_url == "https://api.tokenrouter.com/v1"
        if agent_name == "perception":
            payload = {
                "agent_name": "perception",
                "status": "success",
                "summary": "Login UI",
                "interface_description": "Login form",
                "interface_regions": [{"name": "Form", "description": "Main login"}],
                "components": [{"id": "btn-1", "type": "button", "label": "Sign In", "visible_text": "Sign In"}],
            }
        else:
            payload = {
                "agent_name": agent_name,
                "status": "success",
                "summary": f"{agent_name} TokenRouter check",
                "findings": [
                    {
                        "issue": f"{agent_name} layout observation",
                        "category": "general",
                        "severity": "low",
                        "evidence": "Screenshot shows compact login form",
                        "recommendation": "Maintain consistent spacing",
                        "confidence": 0.88,
                    }
                ],
            }
        return LLMCompletionResult(
            model="openai/gpt-oss-20b",
            content=json.dumps(payload),
            input_tokens=120,
            output_tokens=60,
            finish_reason="stop",
        )

    # 1. Independent execution of all 7 agents
    with patch.object(LLMClient, "chat_completion", autospec=True, side_effect=_mock_chat):
        perc = InterfacePerceptionAgent(settings=settings).run(p_input)
        assert perc.status == "success"
        spec_input = SpecialistAgentInput(
            image_id="tr-img-1",
            image_dimensions={"width": 640, "height": 480},
            perception=perc.model_dump(),
        )
        specialist_results = []
        for cls in (
            VisualDesignAgent,
            UsabilityAgent,
            AccessibilityAgent,
            UXHeuristicsAgent,
            ContentArchitectureAgent,
        ):
            r = cls(settings=settings).run(spec_input)
            assert r.status == "success"
            specialist_results.append(r)

        rec = RecommendationAgent(settings=settings).consolidate(specialist_results, screenshot_context=spec_input)
        assert rec.status == "success"

        # 2. Full LangGraph workflow + telemetry verification
        mock_ocr = OCRExtractionResult(
            image_id="tr-img-1",
            status="success",
            language="eng",
            psm=6,
            processing_time_ms=3,
            image_dimensions={"width": 640, "height": 480},
            total_detected_words=1,
            full_text="Sign In",
            detected_elements=[
                {"text": "Sign In", "confidence": 96.0, "bounding_box": {"x": 40, "y": 50, "width": 100, "height": 32}}
            ],
        )
        with (
            patch("app.orchestration.nodes.get_settings", return_value=settings),
            patch("app.orchestration.nodes.extract_text", return_value=mock_ocr),
        ):
            final = analyze_screenshot(
                screenshot_path=str(img_path),
                image_id="tr-img-1",
                settings=settings,
            )

    assert final["status"] == "success"
    opt = final["execution_metadata"]["optimization_metrics"]
    assert len(opt["agents"]) == len(ALL_AI_AGENTS)
    assert opt["token_usage"]["total_tokens"] > 0
    assert "tr-secret-" not in json.dumps(final)
