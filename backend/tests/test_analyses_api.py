"""API tests for Phase 11 dashboard analysis endpoints (/api/analyze, /api/analyses*)."""

from io import BytesIO
from pathlib import Path
import time
from typing import Any
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings, get_settings
from app.main import app
from app.orchestration import SPECIALIST_AGENT_NAMES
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
        analyses_dir=str(tmp_path / "analyses"),
    )


def _png_bytes() -> bytes:
    img = Image.new("RGB", (600, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), "Login Button", fill=(15, 23, 42), font=ImageFont.load_default(size=24))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _mock_agents() -> dict[str, Any]:
    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="api-shot",
        interface_description="Login button screen",
    )

    specs: dict[str, Any] = {}
    for name in SPECIALIST_AGENT_NAMES:
        m = MagicMock()
        findings = (
            [
                SpecialistFinding(
                    issue="Low contrast on Login button.",
                    category="contrast",
                    severity="high",
                    evidence="Screenshot shows pale Login button text.",
                    recommendation="Increase contrast ratio of Login button text to 4.5:1.",
                    confidence=0.88,
                )
            ]
            if name == "visual_design"
            else []
        )
        m.run.return_value = SpecialistAgentResult(
            agent_name=name,
            status="success",
            summary=f"{name} ok",
            findings=findings,
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
        )
        specs[name] = m

    rec = MagicMock()
    rec.consolidate.return_value = SpecialistAgentResult(
        agent_name="recommendation",
        status="success",
        summary="Consolidated recommendations.",
        findings=[
            SpecialistFinding(
                issue="Low contrast on Login button.",
                category="contrast",
                severity="high",
                evidence="Visual design finding",
                recommendation="Increase contrast ratio of Login button text to at least 4.5:1.",
                confidence=0.90,
            )
        ],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    return {"perception": perc, **specs, "recommendation": rec}


def test_analyze_lifecycle_list_status_detail_and_delete(tmp_path: Path) -> None:
    """Verify /api/analyze -> live status -> detail -> list -> delete workflow cleanly."""
    test_settings = _make_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    fake_agents = _mock_agents()

    def _run_with_fake_agents(*args: Any, **kwargs: Any) -> dict[str, Any]:
        kwargs["agents"] = fake_agents
        from app.orchestration import analyze_screenshot

        return analyze_screenshot(*args, **kwargs)

    try:
        with patch("app.services.analysis_service.analyze_screenshot", side_effect=_run_with_fake_agents):
            resp = client.post(
                "/api/analyze",
                files={"file": ("login.png", _png_bytes(), "image/png")},
            )
            assert resp.status_code == 200
            created = resp.json()
            assert created["success"] is True
            analysis_id = created["analysis_id"]
            assert created["mode"] == "screenshot_only"
            assert created["steps"]["browser"] == "skipped"

            # Poll until background LangGraph run finishes
            final_status: dict[str, Any] = {}
            for _ in range(50):
                status_resp = client.get(f"/api/analyses/{analysis_id}/status")
                assert status_resp.status_code == 200
                final_status = status_resp.json()
                if final_status["status"] in {"completed", "failed", "cancelled"}:
                    break
                time.sleep(0.05)

            assert final_status["status"] == "completed"
            assert final_status["progress_percent"] == 100
            assert final_status["steps"]["validation"] == "success"

        detail_resp = client.get(f"/api/analyses/{analysis_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["analysis_id"] == analysis_id
        assert detail["summary_metrics"]["total_findings"] == 1
        assert detail["result"]["validation"]["validation_status"] == "completed"

        list_resp = client.get("/api/analyses")
        assert list_resp.status_code == 200
        listing = list_resp.json()
        assert listing["overview"]["total_analyses"] == 1
        assert listing["overview"]["completed_analyses"] == 1
        assert listing["analyses"][0]["analysis_id"] == analysis_id

        del_resp = client.delete(f"/api/analyses/{analysis_id}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deleted"] is True

        missing_resp = client.get(f"/api/analyses/{analysis_id}")
        assert missing_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_analyze_rejects_invalid_url_and_invalid_image(tmp_path: Path) -> None:
    """Verify invalid URL and unsupported file extension return clear 400 errors."""
    test_settings = _make_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    try:
        bad_url_resp = client.post(
            "/api/analyze",
            files={"file": ("shot.png", _png_bytes(), "image/png")},
            data={"website_url": "not-a-valid-url"},
        )
        assert bad_url_resp.status_code == 400
        assert bad_url_resp.json()["error"] == "browser_invalid_url"

        bad_file_resp = client.post(
            "/api/analyze",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_file_resp.status_code == 415
    finally:
        app.dependency_overrides.clear()
