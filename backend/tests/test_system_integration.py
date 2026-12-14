"""Phase 13 backend integration, agent edge-case, CORS, and cancellation tests."""

from io import BytesIO
from pathlib import Path
import threading
import time
from typing import Any
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.agents.visual_design_agent import VisualDesignAgent
from app.core.config import Settings, get_settings
from app.main import app
from app.orchestration import SPECIALIST_AGENT_NAMES
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentInput, SpecialistAgentResult
from app.services.llm_client import LLMCompletionResult
from app.validation import run_validation_pipeline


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
        analyses_dir=str(tmp_path / "analyses"),
        reports_dir=str(tmp_path / "reports"),
    )


def _png_bytes() -> bytes:
    img = Image.new("RGB", (400, 200), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "Submit", fill=(0, 0, 0), font=ImageFont.load_default(size=22))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_cors_and_system_status_endpoints(tmp_path: Path) -> None:
    """Verify CORS headers for Vite dev origin and core health/status endpoints."""
    cfg = _make_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    client = TestClient(app)

    try:
        preflight = client.options(
            "/api/analyze",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/llm/status").status_code == 200
        assert client.get("/api/v1/ocr/status").status_code == 200
        assert client.get("/api/v1/agents/perception/status").status_code == 200

        # Ensure CORS header still present on 404 error responses
        err_resp = client.get(
            "/api/analyses/nonexistent_run",
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert err_resp.status_code == 404
        assert err_resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
    finally:
        app.dependency_overrides.clear()


def test_agent_handles_unexpected_output_shapes_and_missing_evidence(tmp_path: Path) -> None:
    """Verify agent unexpected JSON shapes coerce safely and validation rejects empty evidence."""
    cfg = _make_settings(tmp_path)
    mock_client = MagicMock()
    # Unexpected non-standard fields: missing severity, unexpected findings structure with short evidence
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=(
            '{"summary": "Partial check", "findings": ['
            '{"issue": "Weak button contrast", "category": "contrast", '
            '"severity": "INVALID_SEV", "evidence": "na", "recommendation": "Fix contrast", "confidence": 0.8}'
            "]}"
        ),
        input_tokens=20,
        output_tokens=10,
    )
    agent = VisualDesignAgent(settings=cfg, llm_client=mock_client)
    res = agent.run(
        SpecialistAgentInput(image_id="x1", image_dimensions={"width": 800, "height": 600})
    )
    assert res.status == "success"
    assert res.findings[0].severity == "info"  # normalized fallback for unknown severity

    validated = run_validation_pipeline(
        {
            "status": "success",
            "specialist_results": {"visual_design": res.model_dump()},
        }
    )
    assert validated["metrics"]["rejected_findings"] == 1
    assert validated["validated_findings"][0]["validation_status"] == "rejected"


def test_cooperative_cancellation_endpoint_stops_workflow(tmp_path: Path) -> None:
    """Verify POST /api/analyses/{id}/cancel stops queued/running workflow cleanly."""
    cfg = _make_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: cfg
    client = TestClient(app)

    entered_specialist = threading.Event()
    release_specialist = threading.Event()

    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="cancel-shot",
        interface_description="Cancel test screen",
    )

    def _slow_specialist(*args: Any, **kwargs: Any) -> SpecialistAgentResult:
        entered_specialist.set()
        release_specialist.wait(timeout=2.0)
        return SpecialistAgentResult(
            agent_name="visual_design",
            status="success",
            summary="Done",
            findings=[],
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
        )

    specs = {}
    for name in SPECIALIST_AGENT_NAMES:
        m = MagicMock()
        if name == "visual_design":
            m.run.side_effect = _slow_specialist
        else:
            m.run.return_value = SpecialistAgentResult(
                agent_name=name,
                status="success",
                summary=f"{name} ok",
                findings=[],
                execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
            )
        specs[name] = m

    rec = MagicMock()
    rec.consolidate.return_value = SpecialistAgentResult(
        agent_name="recommendation",
        status="success",
        summary="Done",
        findings=[],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    fake_agents = {"perception": perc, **specs, "recommendation": rec}

    def _run_with_mocks(*args: Any, **kwargs: Any) -> dict[str, Any]:
        kwargs["agents"] = fake_agents
        from app.orchestration import analyze_screenshot

        return analyze_screenshot(*args, **kwargs)

    try:
        with patch("app.services.analysis_service.analyze_screenshot", side_effect=_run_with_mocks):
            start_resp = client.post(
                "/api/analyze",
                files={"file": ("cancel.png", _png_bytes(), "image/png")},
            )
            assert start_resp.status_code == 200
            analysis_id = start_resp.json()["analysis_id"]

            assert entered_specialist.wait(timeout=3.0)
            cancel_resp = client.post(f"/api/analyses/{analysis_id}/cancel")
            assert cancel_resp.status_code == 200
            assert cancel_resp.json()["success"] is True
            release_specialist.set()

            final_state = {}
            for _ in range(50):
                st = client.get(f"/api/analyses/{analysis_id}/status").json()
                final_state = st
                if st["status"] in {"cancelled", "completed", "failed"}:
                    break
                time.sleep(0.05)

            assert final_state["status"] == "cancelled"
            rec.consolidate.assert_not_called()
    finally:
        release_specialist.set()
        app.dependency_overrides.clear()
