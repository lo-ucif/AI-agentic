"""Unit and API tests for Phase 12 JSON & HTML reporting system."""

from io import BytesIO
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import ReportGenerationError
from app.main import app
from app.orchestration import SPECIALIST_AGENT_NAMES
from app.reporting import (
    HTMLReporter,
    JSONReporter,
    ReportManager,
    UIUXAnalysisReport,
)
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult, SpecialistFinding


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="groq",
        llm_api_key="gsk_super_secret_report_key_123456",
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


def _sample_record(
    *,
    analysis_id: str = "rep-001",
    with_browser: bool = True,
    with_missing_screenshot: bool = False,
    arabic_text: bool = False,
    partial: bool = False,
) -> dict[str, Any]:
    issue_text = (
        "تباين الألوان ضعيف في زر تسجيل الدخول"
        if arabic_text
        else "Low contrast on primary Login button."
    )
    summary_text = (
        "ملخص التحليل: يوجد تحسن مطلوب في التباين ووضوح القوائم."
        if arabic_text
        else "Usability evaluation completed across visual, accessibility, and browser signals."
    )

    specialist_results: dict[str, Any] = {
        "visual_design": {
            "agent_name": "visual_design",
            "status": "success",
            "summary": "Contrast and spacing review completed.",
            "findings": [
                {
                    "issue": issue_text,
                    "category": "contrast",
                    "severity": "high",
                    "evidence": "Screenshot bottom center shows light text on Login button.",
                    "recommendation": "Increase button contrast ratio to at least 4.5:1.",
                    "confidence": 0.91,
                }
            ],
        },
        "usability": None
        if partial
        else {
            "agent_name": "usability",
            "status": "success",
            "summary": "Clear main flow.",
            "findings": [],
        },
        "accessibility": {
            "agent_name": "accessibility",
            "status": "success",
            "summary": "1 contrast issue flagged.",
            "findings": [],
        },
        "ux_heuristics": None
        if partial
        else {
            "agent_name": "ux_heuristics",
            "status": "success",
            "summary": "Heuristics reviewed.",
            "findings": [],
        },
        "content_architecture": {
            "agent_name": "content_architecture",
            "status": "success",
            "summary": "Content structured well.",
            "findings": [],
        },
    }

    browser_analysis = (
        {
            "status": "success",
            "page_info": {"url": "https://example.com/login", "title": "Login Page"},
            "interactions": [
                {
                    "element": "Help Button",
                    "action": "click",
                    "status": "success",
                    "observation": "Opened inline help tooltip.",
                }
            ],
            "navigation_results": [
                {"label": "Home", "status": "ok", "http_status": 200, "observation": "HTTP 200"}
            ],
            "form_results": [
                {"form_selector": "#login", "field_count": 2, "issues": []}
            ],
            "console_errors": [],
            "network_errors": [],
        }
        if with_browser
        else None
    )

    return {
        "analysis_id": analysis_id,
        "image_id": None if with_missing_screenshot else "img-001",
        "filename": None if with_missing_screenshot else "login.png",
        "image": {}
        if with_missing_screenshot
        else {
            "image_id": "img-001",
            "filename": "login.png",
            "width": 1280,
            "height": 720,
            "format": "PNG",
            "channels": 3,
        },
        "website_url": "https://example.com/login" if with_browser else None,
        "mode": "screenshot_and_url" if with_browser else "screenshot_only",
        "status": "partial_success" if partial else "completed",
        "created_at": "2026-12-14T15:00:00+00:00",
        "completed_at": "2026-12-14T15:00:05+00:00",
        "result": {
            "status": "partial_success" if partial else "success",
            "summary": summary_text,
            "perception": {"agent_name": "perception", "status": "success"},
            "specialist_results": specialist_results,
            "browser_analysis": browser_analysis,
            "recommendations": {
                "agent_name": "recommendation",
                "status": "success",
                "summary": "1 prioritized recommendation.",
                "findings": [
                    {
                        "issue": issue_text,
                        "category": "contrast",
                        "severity": "high",
                        "recommendation": "Increase button contrast ratio to at least 4.5:1.",
                    }
                ],
            },
            "validation": {
                "validation_status": "completed",
                "overall_quality_score": 92,
                "summary": "Validated 1 finding cleanly.",
                "metrics": {
                    "total_findings": 1,
                    "validated_findings": 1,
                    "needs_review": 0,
                    "uncertain_findings": 0,
                    "rejected_findings": 0,
                    "duplicate_findings": 0,
                    "average_confidence": 0.91,
                },
                "validated_findings": [
                    {
                        "finding_id": "VD-001",
                        "source_agent": "visual_design",
                        "source_agents": ["visual_design"],
                        "issue": issue_text,
                        "category": "contrast",
                        "severity": "high",
                        "evidence": "Screenshot shows light grey button text; leaked key gsk_super_secret_report_key_123456 should scrub.",
                        "evidence_source": "screenshot",
                        "recommendation": "Increase button contrast ratio to at least 4.5:1.",
                        "confidence": 0.91,
                        "validation_status": "validated",
                        "validation_reasons": [],
                    }
                ],
                "duplicate_groups": [],
                "contradictions": [],
                "quality_metrics": {
                    "evidence_completeness": 1.0,
                    "confidence_quality": 0.95,
                    "finding_consistency": 1.0,
                    "uniqueness_score": 1.0,
                    "recommendation_relevance": 1.0,
                    "validation_coverage": 1.0,
                },
            },
            "errors": [],
            "execution_metadata": {
                "workflow_id": analysis_id,
                "execution_time": 4.2,
                "agents": {"visual_design": "success", "validation": "success"},
            },
        },
    }


def test_1_json_report_generation_schema_and_secret_scrubbing() -> None:
    """1. JSONReporter produces valid versioned UTF-8 JSON without exposing secrets."""
    reporter = JSONReporter()
    report_model = reporter.build(_sample_record(analysis_id="rep-json-1"))
    assert isinstance(report_model, UIUXAnalysisReport)
    assert report_model.report_version == "1.0.0"
    assert report_model.quality_score == 92
    assert report_model.executive_summary.severity_counts["high"] == 1

    rendered = reporter.render(report_model)
    assert "gsk_super_secret_report_key_123456" not in rendered
    parsed = json.loads(rendered)
    assert parsed["analysis_id"] == "rep-json-1"
    assert parsed["playwright_results"]["page_info"]["title"] == "Login Page"


def test_2_and_3_html_generation_and_optional_playwright_section() -> None:
    """2 & 3. HTMLReporter renders all sections and omits Playwright section when browser was not run."""
    html_reporter = HTMLReporter()

    with_pw = html_reporter.render(_sample_record(with_browser=True), screenshot_src="assets/screenshot.png")
    assert "UI/UX Evaluation Report" in with_pw
    assert "Playwright Browser Analysis" in with_pw
    assert "https://example.com/login" in with_pw
    assert 'src="assets/screenshot.png"' in with_pw
    assert "Validation & Quality Assurance" in with_pw

    without_pw = html_reporter.render(_sample_record(with_browser=False))
    assert "UI/UX Evaluation Report" in without_pw
    assert "Playwright Browser Analysis" not in without_pw


def test_4_and_5_partial_results_and_unicode_arabic_support(tmp_path: Path) -> None:
    """4 & 5. Partial specialist results and Arabic UTF-8 strings serialize and render intact."""
    cfg = _make_settings(tmp_path)
    manager = ReportManager(settings=cfg)
    record = _sample_record(analysis_id="rep-arabic", partial=True, arabic_text=True)

    bundle = manager.generate_reports(record)
    json_text = Path(bundle["json_path"]).read_text(encoding="utf-8")
    html_text = Path(bundle["html_path"]).read_text(encoding="utf-8")

    assert "تباين الألوان ضعيف في زر تسجيل الدخول" in json_text
    assert "تباين الألوان ضعيف في زر تسجيل الدخول" in html_text
    assert "Agent output unavailable for this run." in html_text


def test_6_and_7_missing_screenshot_and_invalid_report_data(tmp_path: Path) -> None:
    """6 & 7. Missing screenshot degrades gracefully; invalid input raises ReportGenerationError."""
    cfg = _make_settings(tmp_path)
    manager = ReportManager(settings=cfg)

    no_shot = manager.generate_reports(_sample_record(analysis_id="rep-noshot", with_missing_screenshot=True))
    assert no_shot["asset_path"] is None
    html_text = Path(no_shot["html_path"]).read_text(encoding="utf-8")
    assert "Screenshot preview file is unavailable" in html_text

    reporter = JSONReporter()
    with pytest.raises(ReportGenerationError):
        reporter.build("{not-valid-json")
    with pytest.raises(ReportGenerationError):
        reporter.build({"specialist_results": {}})  # missing analysis_id
    with pytest.raises(ReportGenerationError):
        reporter.build({"analysis_id": "x", "result": {"specialist_results": ["bad"]}})


def test_9_unique_report_storage_never_overwrites_previous_reports(tmp_path: Path) -> None:
    """9. Stored reports go to unique folders and protect prior reports when allow_overwrite=False."""
    cfg = _make_settings(tmp_path)
    manager = ReportManager(settings=cfg)

    shot_path = tmp_path / "shot.png"
    Image.new("RGB", (320, 200), color=(240, 240, 240)).save(shot_path, format="PNG")

    rec1 = _sample_record(analysis_id="001")
    rec1["screenshot_path"] = str(shot_path)

    first = manager.generate_reports(rec1, allow_overwrite=False)
    second = manager.generate_reports(rec1, allow_overwrite=False)

    assert Path(first["report_dir"]).name == "analysis_001"
    assert Path(second["report_dir"]).name == "analysis_001_v2"
    assert Path(first["json_path"]).is_file()
    assert Path(first["html_path"]).is_file()
    assert (Path(first["report_dir"]) / "assets" / "screenshot.png").is_file()
    assert Path(second["json_path"]).is_file()


def _png_bytes() -> bytes:
    img = Image.new("RGB", (500, 250), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((30, 30), "Sign In", fill=(0, 0, 0), font=ImageFont.load_default(size=24))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _mock_agents() -> dict[str, Any]:
    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="rep-api",
        interface_description="Sign In screen",
    )

    specs: dict[str, Any] = {}
    for name in SPECIALIST_AGENT_NAMES:
        m = MagicMock()
        findings = (
            [
                SpecialistFinding(
                    issue="Low contrast on Sign In heading.",
                    category="contrast",
                    severity="medium",
                    evidence="Screenshot top-left shows Sign In heading.",
                    recommendation="Darken heading color.",
                    confidence=0.87,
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
        summary="1 consolidated recommendation.",
        findings=[
            SpecialistFinding(
                issue="Low contrast on Sign In heading.",
                category="contrast",
                severity="medium",
                evidence="Visual design finding",
                recommendation="Increase contrast of Sign In heading to 4.5:1.",
                confidence=0.90,
            )
        ],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    return {"perception": perc, **specs, "recommendation": rec}


def test_8_report_download_endpoints_and_reused_validation(tmp_path: Path) -> None:
    """8. /report/json, /report/html, and /report/assets/* reuse persisted results cleanly."""
    test_settings = _make_settings(tmp_path)
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)

    fake_agents = _mock_agents()

    def _run_with_mocks(*args: Any, **kwargs: Any) -> dict[str, Any]:
        kwargs["agents"] = fake_agents
        from app.orchestration import analyze_screenshot

        return analyze_screenshot(*args, **kwargs)

    try:
        with patch("app.services.analysis_service.analyze_screenshot", side_effect=_run_with_mocks):
            import time

            resp = client.post(
                "/api/analyze",
                files={"file": ("signin.png", _png_bytes(), "image/png")},
            )
            assert resp.status_code == 200
            analysis_id = resp.json()["analysis_id"]

            for _ in range(50):
                st = client.get(f"/api/analyses/{analysis_id}/status").json()
                if st["status"] in {"completed", "failed"}:
                    break
                time.sleep(0.05)
            assert st["status"] == "completed"

        # Calling report endpoints must NOT invoke agents again
        call_count_before = fake_agents["visual_design"].run.call_count

        json_resp = client.get(f"/api/analyses/{analysis_id}/report/json?download=true")
        assert json_resp.status_code == 200
        assert "attachment;" in json_resp.headers.get("content-disposition", "")
        parsed = json_resp.json()
        assert parsed["analysis_id"] == analysis_id
        assert parsed["report_version"] == "1.0.0"

        html_resp = client.get(f"/api/analyses/{analysis_id}/report/html")
        assert html_resp.status_code == 200
        assert "text/html" in html_resp.headers.get("content-type", "")
        assert "assets/screenshot.png" in html_resp.text

        asset_resp = client.get(f"/api/analyses/{analysis_id}/report/assets/screenshot.png")
        assert asset_resp.status_code == 200
        assert asset_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

        assert fake_agents["visual_design"].run.call_count == call_count_before

        missing_resp = client.get("/api/analyses/nonexistent_id_999/report/json")
        assert missing_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
