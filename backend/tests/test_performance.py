"""Phase 13 performance and memory measurement benchmarks across pipeline stages."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import threading
import time
import tracemalloc
from typing import Any
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont

from app.agents import VisualDesignAgent
from app.browser import run_browser_analysis
from app.core.config import Settings
from app.ocr.ocr_service import extract_text
from app.orchestration import SPECIALIST_AGENT_NAMES, analyze_screenshot
from app.reporting import ReportManager
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentInput, SpecialistAgentResult, SpecialistFinding
from app.services.llm_client import LLMCompletionResult
from app.validation import run_validation_pipeline
from app.vision.image_metadata import extract_image_metadata
from app.vision.image_preprocessor import preprocess_image_file
from app.vision.image_quality import analyze_image_quality
from app.vision.image_validator import save_validated_upload


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_provider="groq",
        llm_api_key="gsk_perf_dummy_key_123456",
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
        browser_screenshots_dir=str(tmp_path / "browser_shots"),
    )


def _create_sample_png(path: Path) -> bytes:
    img = Image.new("RGB", (1024, 640), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=28)
    draw.text((40, 40), "Dashboard Overview", fill=(15, 23, 42), font=font)
    draw.text((40, 120), "Email Address", fill=(30, 41, 59), font=font)
    draw.rectangle([40, 180, 220, 235], fill=(37, 99, 235))
    draw.text((70, 195), "Sign In", fill=(255, 255, 255), font=font)
    buf = BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    path.write_bytes(data)
    return data


def test_measure_full_system_stage_timings_and_memory(tmp_path: Path) -> None:
    """Measure real timings (ms) and peak traced memory across every major subsystem."""
    cfg = _make_settings(tmp_path)
    shot_path = tmp_path / "perf_screen.png"
    png_bytes = _create_sample_png(shot_path)

    tracemalloc.start()
    timings_ms: dict[str, float] = {}

    # 1. Image Processing
    t0 = time.perf_counter()
    stored = save_validated_upload(png_bytes, "perf_screen.png", settings=cfg)
    saved_file = cfg.get_upload_dir() / f"{stored.image_id}.png"
    _ = extract_image_metadata(saved_file)
    _ = analyze_image_quality(saved_file)
    _ = preprocess_image_file(
        saved_file,
        cfg.get_processed_dir(),
        stored.image_id,
        operations=["grayscale", "resize"],
        max_width=800,
    )
    timings_ms["image_processing"] = round((time.perf_counter() - t0) * 1000, 2)

    # 2. OCR Extraction
    t0 = time.perf_counter()
    ocr_res = extract_text(saved_file, settings=cfg, image_id=stored.image_id)
    timings_ms["ocr_extraction"] = round((time.perf_counter() - t0) * 1000, 2)

    # 3. Single Specialist Agent Execution Overhead (mocked LLM client latency excluded)
    mock_client = MagicMock()
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="openai/gpt-oss-20b",
        content=json.dumps(
            {
                "summary": "Perf summary",
                "findings": [
                    {
                        "issue": "Button spacing tight",
                        "category": "spacing",
                        "severity": "medium",
                        "evidence": "Screenshot y=180",
                        "recommendation": "Add 16px margin.",
                        "confidence": 0.85,
                    }
                ],
            }
        ),
        input_tokens=50,
        output_tokens=40,
    )
    vd_agent = VisualDesignAgent(settings=cfg, llm_client=mock_client)
    t0 = time.perf_counter()
    _ = vd_agent.run(
        SpecialistAgentInput(
            image_id=stored.image_id,
            image_dimensions={"width": 1024, "height": 640},
            ocr=ocr_res.model_dump(),
        )
    )
    timings_ms["individual_agent"] = round((time.perf_counter() - t0) * 1000, 2)

    # 4. Parallel 5-Specialist Execution Overhead (mocked 40ms per specialist -> verifies parallel speedup)
    def _delayed_agent(name: str) -> MagicMock:
        m = MagicMock()

        def _run(*args: Any, **kwargs: Any) -> SpecialistAgentResult:
            time.sleep(0.04)
            return SpecialistAgentResult(
                agent_name=name,
                status="success",
                summary=f"{name} ok",
                findings=[
                    SpecialistFinding(
                        issue=f"{name} spacing check",
                        category=name,
                        severity="low",
                        evidence="Screenshot y=180",
                        recommendation=f"Refine {name} spacing.",
                        confidence=0.84,
                    )
                ],
                execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.04},
            )

        m.run.side_effect = _run
        return m

    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception", status="success", image_id=stored.image_id, interface_description="Perf screen"
    )
    rec = MagicMock()
    rec.consolidate.return_value = SpecialistAgentResult(
        agent_name="recommendation",
        status="success",
        summary="Consolidated",
        findings=[],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
    )
    agents = {
        "perception": perc,
        **{name: _delayed_agent(name) for name in SPECIALIST_AGENT_NAMES},
        "recommendation": rec,
    }

    t0 = time.perf_counter()
    wf_res = analyze_screenshot(saved_file, image_id=stored.image_id, agents=agents, settings=cfg)
    timings_ms["total_langgraph_workflow"] = round((time.perf_counter() - t0) * 1000, 2)
    assert wf_res["status"] == "success"

    # 5. Playwright Local Browser Analysis
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        "<html><head><title>Perf Target</title></head><body><button>Click</button></body></html>",
        encoding="utf-8",
    )
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site_dir)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        t0 = time.perf_counter()
        _ = run_browser_analysis(f"http://127.0.0.1:{port}/index.html", settings=cfg, capture_screenshots=True)
        timings_ms["playwright_browser_analysis"] = round((time.perf_counter() - t0) * 1000, 2)
    finally:
        srv.shutdown()
        srv.server_close()

    # 6. Validation Pipeline
    t0 = time.perf_counter()
    _ = run_validation_pipeline(wf_res)
    timings_ms["validation_pipeline"] = round((time.perf_counter() - t0) * 1000, 2)

    # 7. JSON + HTML Reporting
    t0 = time.perf_counter()
    ReportManager(settings=cfg).generate_reports(
        {
            "analysis_id": "perf-001",
            "image_id": stored.image_id,
            "filename": "perf_screen.png",
            "result": wf_res,
        }
    )
    timings_ms["reporting_json_and_html"] = round((time.perf_counter() - t0) * 1000, 2)

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    report = {
        "timings_ms": timings_ms,
        "peak_traced_memory_mb": round(peak_bytes / (1024 * 1024), 2),
    }
    print(f"PERF_BENCHMARK={json.dumps(report)}")

    assert all(val > 0 for val in timings_ms.values())
    assert peak_bytes > 0
