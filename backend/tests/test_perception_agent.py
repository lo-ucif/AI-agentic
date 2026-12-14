"""Unit, endpoint, and optional live integration tests for Phase 06 Perception Agent."""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from pydantic import ValidationError
import pytest

from app.agents.perception_agent import (
    InterfacePerceptionAgent,
    build_perception_user_prompt,
    model_supports_vision,
    validate_perception_bounds,
)
from app.api.routes.perception import get_perception_service_with_settings
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ImageNotFoundError,
    InvalidLLMResponseError,
    LLMEmptyResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    OCRResultNotFoundError,
    VisionNotSupportedError,
)
from app.main import app
from app.ocr.ocr_models import BoundingBox, ImageDimensions, OCRExtractionResult, OCRTextElement
from app.prompts import load_system_prompt
from app.schemas.perception import (
    DetectedComponent,
    PerceptionBoundingBox,
    PerceptionInput,
    PerceptionResult,
)
from app.services.llm_client import LLMCompletionResult
from app.services.perception_service import PerceptionService
from app.vision.image_metadata import ImageMetadata


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "llm_provider": "groq",
        "llm_api_key": "gsk_dummy_test_key_123456",
        "llm_base_url": "https://api.groq.com/openai/v1",
        "llm_model": "openai/gpt-oss-20b",
        "upload_dir": str(tmp_path / "uploads"),
        "processed_dir": str(tmp_path / "processed"),
        "annotated_dir": str(tmp_path / "annotated"),
        "ocr_dir": str(tmp_path / "ocr"),
        "perception_dir": str(tmp_path / "perception"),
        "ocr_default_language": "eng",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_sample_input(image_id: str = "img001") -> PerceptionInput:
    metadata = ImageMetadata(
        width=900,
        height=420,
        aspect_ratio=2.1429,
        channels=3,
        format="PNG",
        color_mode="RGB",
        file_size=18500,
    )
    ocr = OCRExtractionResult(
        image_id=image_id,
        status="success",
        source_variant="original",
        image_dimensions=ImageDimensions(width=900, height=420),
        language="eng",
        psm=6,
        total_detected_words=2,
        full_text="Welcome\nLogin",
        detected_elements=[
            OCRTextElement(
                text="Welcome",
                confidence=96.0,
                bounding_box=BoundingBox(x=60, y=40, width=180, height=32),
            ),
            OCRTextElement(
                text="Login",
                confidence=97.5,
                bounding_box=BoundingBox(x=85, y=135, width=90, height=35),
            ),
        ],
        words=[],
        processing_time_ms=120,
    )
    return PerceptionInput.from_sources(
        image_id=image_id,
        metadata=metadata,
        ocr=ocr,
        quality={"resolution": {"tier": "standard"}, "warnings": []},
    )


def _create_ui_screenshot(path: Path) -> bytes:
    img = Image.new("RGB", (900, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=36)
    draw.text((60, 40), "Welcome to our website", fill=(15, 23, 42), font=font)
    draw.rectangle([60, 120, 280, 195], fill=(235, 242, 252))
    draw.text((85, 135), "Login", fill=(15, 23, 42), font=font)
    draw.text((60, 230), "Email", fill=(15, 23, 42), font=font)
    draw.text((60, 300), "Password", fill=(15, 23, 42), font=font)
    img.save(path, format="PNG")
    return path.read_bytes()


def test_load_perception_prompt_and_input_building(tmp_path: Path) -> None:
    """1, 2 & 3. Verify loading perception.txt, building PerceptionInput, and prompt construction."""
    prompt = load_system_prompt("perception")
    assert "perception" in prompt.lower()

    p_input = _make_sample_input()
    assert p_input.image_dimensions.width == 900
    assert p_input.ocr.total_detected_words == 2

    text_prompt = build_perception_user_prompt(p_input, vision_enabled=False)
    assert "NO screenshot image is attached" in text_prompt
    assert "Welcome" in text_prompt
    assert "900x420" in text_prompt

    vision_prompt = build_perception_user_prompt(p_input, vision_enabled=True)
    assert "Both the screenshot image and OCR/metadata are attached" in vision_prompt

    cfg = _make_settings(tmp_path)
    assert model_supports_vision("openai/gpt-oss-20b", cfg) is False
    assert model_supports_vision("gpt-4o", cfg) is True


def test_agent_mocked_text_only_and_vision_execution(tmp_path: Path) -> None:
    """4 & 5. Verify Perception Agent parses valid JSON in both text-only and vision modes."""
    sample_payload = {
        "agent_name": "perception",
        "status": "success",
        "summary": "Login page with heading and login button.",
        "interface_description": {
            "platform_hint": "web",
            "page_purpose": "User login",
            "overall_structure": "Single column form",
        },
        "main_regions": [
            {
                "region_id": "REGION-001",
                "name": "main_content",
                "description": "Primary login section",
                "bounding_box": {"x": 50, "y": 30, "width": 800, "height": 360},
                "confidence": 0.9,
            }
        ],
        "detected_components": [
            {
                "component_id": "COMP-001",
                "component_type": "heading",
                "label": "Welcome",
                "visible_text": "Welcome",
                "region": "main_content",
                "evidence": {
                    "source": "ocr",
                    "description": "OCR text 'Welcome' near top.",
                    "bounding_box": {"x": 60, "y": 40, "width": 180, "height": 32},
                },
                "confidence": 0.95,
                "verification_status": "confirmed",
            },
            {
                "component_id": "COMP-002",
                "component_type": "button",
                "label": "Login",
                "visible_text": "Login",
                "region": "main_content",
                "evidence": {
                    "source": "ocr",
                    "description": "OCR text 'Login'.",
                    "bounding_box": {"x": 85, "y": 135, "width": 90, "height": 35},
                },
                "confidence": 0.92,
                "verification_status": "confirmed",
            },
        ],
        "uncertain_observations": [],
        "observations": [],
        "findings": [],
        "limitations": [],
        "errors": [],
    }

    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(sample_payload),
        input_tokens=400,
        output_tokens=200,
    )

    cfg = _make_settings(tmp_path)
    agent = InterfacePerceptionAgent(llm_client=mock_client, settings=cfg)
    result = agent.run(_make_sample_input())

    assert result.agent_name == "perception"
    assert result.status == "success"
    assert result.vision_used is False
    assert result.platform_hint == "web"
    assert len(result.interface_regions) == 1
    assert len(result.components) == 2
    assert result.components[0].type == "heading"
    assert result.components[1].type == "button"
    assert any("vision" in lim.lower() for lim in result.limitations)

    # Verify multimodal image attachment when vision-capable model is configured
    img_path = tmp_path / "shot.png"
    _create_ui_screenshot(img_path)
    vision_cfg = _make_settings(tmp_path, llm_model="gpt-4o")
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="gpt-4o",
        content=f"```json\n{json.dumps(sample_payload)}\n```",
    )
    vision_agent = InterfacePerceptionAgent(llm_client=mock_client, settings=vision_cfg)
    vision_result = vision_agent.run(_make_sample_input(), image_path=img_path)

    assert vision_result.vision_used is True
    sent_messages = mock_client.chat_completion.call_args.args[0]
    assert isinstance(sent_messages[1]["content"], list)
    assert sent_messages[1]["content"][1]["type"] == "image_url"


def test_agent_handles_invalid_and_empty_llm_responses(tmp_path: Path) -> None:
    """6 & 7. Verify malformed JSON and empty LLM responses raise clear errors."""
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    cfg = _make_settings(tmp_path)
    agent = InterfacePerceptionAgent(llm_client=mock_client, settings=cfg)

    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content="This is not JSON at all",
    )
    with pytest.raises(InvalidLLMResponseError):
        agent.run(_make_sample_input())

    mock_client.chat_completion.side_effect = LLMEmptyResponseError()
    with pytest.raises(LLMEmptyResponseError):
        agent.run(_make_sample_input())


def test_bounding_box_and_confidence_validation(tmp_path: Path) -> None:
    """8 & 9. Verify bounding-box bounds checking and confidence validation."""
    with pytest.raises(ValidationError):
        PerceptionBoundingBox(x=-1, y=0, width=10, height=10)

    with pytest.raises(ValidationError):
        DetectedComponent(id="C1", type="button", confidence=1.5)

    out_of_bounds_result = PerceptionResult(
        image_id="img001",
        interface_description="Test",
        components=[
            DetectedComponent(
                id="C1",
                type="button",
                bounding_box=PerceptionBoundingBox(x=850, y=10, width=100, height=40),
                confidence=0.9,
            )
        ],
    )
    with pytest.raises(InvalidLLMResponseError):
        validate_perception_bounds(out_of_bounds_result, 900, 420)

    # Agent omits out-of-bounds boxes from LLM and records uncertainty instead of failing bounds invariant
    bad_box_payload = {
        "agent_name": "perception",
        "status": "success",
        "interface_description": "Test",
        "components": [
            {
                "id": "COMP-001",
                "type": "button",
                "label": "Login",
                "bounding_box": {"x": 850, "y": 10, "width": 200, "height": 40},
                "confidence": 0.9,
            }
        ],
    }
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(bad_box_payload),
    )
    agent = InterfacePerceptionAgent(llm_client=mock_client, settings=_make_settings(tmp_path))
    parsed = agent.run(_make_sample_input())
    assert parsed.components[0].bounding_box is None
    assert len(parsed.uncertainties) == 1

    # Out-of-range confidence from LLM raises InvalidLLMResponseError
    bad_conf_payload = {
        "agent_name": "perception",
        "status": "success",
        "interface_description": "Test",
        "components": [{"id": "COMP-001", "type": "button", "confidence": 1.8}],
    }
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(bad_conf_payload),
    )
    with pytest.raises(InvalidLLMResponseError):
        agent.run(_make_sample_input())


def test_missing_image_missing_ocr_and_api_errors(tmp_path: Path) -> None:
    """10, 11 & 12. Verify missing image, missing OCR, rate limit, timeout, and vision errors."""
    cfg = _make_settings(tmp_path)
    service = PerceptionService(settings=cfg)

    with pytest.raises(ImageNotFoundError):
        service.analyze_image("missing1234")

    # Upload an image without running OCR -> OCRResultNotFoundError
    img_path = tmp_path / "ui.png"
    img_bytes = _create_ui_screenshot(img_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        client = TestClient(app)
        up = client.post(
            "/api/v1/images/upload",
            files={"file": ("ui.png", img_bytes, "image/png")},
        )
        image_id = up.json()["image"]["image_id"]

        with pytest.raises(OCRResultNotFoundError):
            service.analyze_image(image_id)

        no_ocr_resp = client.post(f"/api/v1/agents/perception/{image_id}/analyze")
        assert no_ocr_resp.status_code == 404
        assert no_ocr_resp.json()["error"] == "ocr_result_not_found"
    finally:
        app.dependency_overrides.clear()

    # Rate limit, timeout, and unsupported vision errors
    mock_client = MagicMock()
    mock_client.default_model = "openai/gpt-oss-20b"
    agent = InterfacePerceptionAgent(llm_client=mock_client, settings=cfg)

    mock_client.chat_completion.side_effect = LLMRateLimitError("Rate limited", retry_after=5.0)
    with pytest.raises(LLMRateLimitError):
        agent.run(_make_sample_input())

    mock_client.chat_completion.side_effect = LLMTimeoutError("Timed out")
    with pytest.raises(LLMTimeoutError):
        agent.run(_make_sample_input())

    with pytest.raises(VisionNotSupportedError):
        agent.run(_make_sample_input(), image_path=img_path, use_vision=True)


def test_perception_api_endpoints_end_to_end_mocked_llm(tmp_path: Path) -> None:
    """13. Verify GET /status, POST /analyze, and GET /results endpoints."""
    cfg = _make_settings(tmp_path)
    img_bytes = _create_ui_screenshot(tmp_path / "ui.png")

    mock_llm = MagicMock()
    mock_llm.default_model = "openai/gpt-oss-20b"
    mock_llm.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(
            {
                "agent_name": "perception",
                "status": "success",
                "interface_description": "Login form screen",
                "interface_regions": [
                    {
                        "name": "main_content",
                        "description": "Login form",
                        "bounding_box": {"x": 40, "y": 30, "width": 500, "height": 340},
                    }
                ],
                "components": [
                    {
                        "id": "COMP-001",
                        "type": "button",
                        "label": "Login",
                        "visible_text": "Login",
                        "bounding_box": {"x": 85, "y": 135, "width": 90, "height": 35},
                        "confidence": 0.94,
                        "evidence_source": "ocr",
                    }
                ],
                "observations": [],
                "uncertainties": [],
                "limitations": [],
            }
        ),
    )

    mock_service = PerceptionService(
        settings=cfg,
        agent=InterfacePerceptionAgent(llm_client=mock_llm, settings=cfg),
    )

    app.dependency_overrides[get_settings] = lambda: cfg
    app.dependency_overrides[get_perception_service_with_settings] = lambda: mock_service
    try:
        client = TestClient(app)

        status_resp = client.get("/api/v1/agents/perception/status")
        assert status_resp.status_code == 200
        status_json = status_resp.json()
        assert status_json["available"] is True
        assert status_json["prompt_available"] is True
        assert status_json["llm_configured"] is True
        assert status_json["vision_supported"] is False
        assert status_json["ocr_available"] is True

        up_resp = client.post(
            "/api/v1/images/upload",
            files={"file": ("login.png", img_bytes, "image/png")},
        )
        image_id = up_resp.json()["image"]["image_id"]

        ocr_resp = client.post(
            f"/api/v1/ocr/{image_id}/extract",
            json={"language": "eng", "psm": 6},
        )
        assert ocr_resp.status_code == 200

        analyze_resp = client.post(f"/api/v1/agents/perception/{image_id}/analyze")
        assert analyze_resp.status_code == 200
        analyzed = analyze_resp.json()
        assert analyzed["agent_name"] == "perception"
        assert analyzed["image_id"] == image_id
        assert analyzed["components"][0]["type"] == "button"
        assert analyzed["components"][0]["visible_text"] == "Login"

        results_resp = client.get(f"/api/v1/agents/perception/{image_id}/results")
        assert results_resp.status_code == 200
        assert results_resp.json()["components"][0]["id"] == "COMP-001"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(
    os.getenv("RUN_LLM_INTEGRATION") != "1",
    reason="Optional live Perception Agent test; set RUN_LLM_INTEGRATION=1 to execute.",
)
def test_manual_live_perception_integration(tmp_path: Path) -> None:
    """Optional live integration test executing Perception Agent against configured LLM."""
    get_settings.cache_clear()
    base = get_settings()
    base.validate_llm_config()

    live_cfg = base.model_copy(
        update={
            "upload_dir": str(tmp_path / "uploads"),
            "processed_dir": str(tmp_path / "processed"),
            "annotated_dir": str(tmp_path / "annotated"),
            "ocr_dir": str(tmp_path / "ocr"),
            "perception_dir": str(tmp_path / "perception"),
        }
    )
    img_bytes = _create_ui_screenshot(tmp_path / "live_ui.png")

    app.dependency_overrides[get_settings] = lambda: live_cfg
    try:
        client = TestClient(app)
        up = client.post(
            "/api/v1/images/upload",
            files={"file": ("live_ui.png", img_bytes, "image/png")},
        )
        assert up.status_code == 200
        image_id = up.json()["image"]["image_id"]

        ocr = client.post(f"/api/v1/ocr/{image_id}/extract", json={"language": "eng", "psm": 6})
        assert ocr.status_code == 200

        resp = client.post(f"/api/v1/agents/perception/{image_id}/analyze")
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_name"] == "perception"
        assert data["status"] in {"success", "partial"}
        assert isinstance(data["interface_description"], str) and data["interface_description"].strip()
        assert (
            len(data["components"]) + len(data["interface_regions"]) + len(data["uncertainties"])
            >= 1
        )
    finally:
        app.dependency_overrides.clear()
