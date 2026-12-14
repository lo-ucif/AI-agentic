"""Full-stack Phase 13 Playwright E2E tests: Real Chromium + React + FastAPI + LangGraph."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import threading
import time
from typing import Any
from unittest.mock import MagicMock, patch
from urllib.request import urlopen

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright
import pytest
import uvicorn

from app.core.config import Settings, get_settings
from app.core.exceptions import LLMRateLimitError
from app.main import app
from app.orchestration import SPECIALIST_AGENT_NAMES
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult, SpecialistFinding

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http_ready(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            with urlopen(url, timeout=1.0) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError(f"Server did not become ready at {url} within {timeout_s}s")


def _create_png(path: Path) -> Path:
    img = Image.new("RGB", (800, 480), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=28)
    draw.text((40, 40), "Login Dashboard", fill=(15, 23, 42), font=font)
    draw.text((40, 140), "Email", fill=(51, 65, 85), font=font)
    draw.rectangle([40, 220, 220, 275], fill=(37, 99, 235))
    draw.text((75, 235), "Sign In", fill=(255, 255, 255), font=font)
    img.save(path, format="PNG")
    return path


def _build_mock_agents(*, fail_usability: bool = False) -> dict[str, Any]:
    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="e2e-shot",
        interface_description="Login page with Sign In button.",
    )

    specs: dict[str, Any] = {}
    for name in SPECIALIST_AGENT_NAMES:
        m = MagicMock()
        if name == "usability" and fail_usability:
            m.run.side_effect = LLMRateLimitError(
                "Simulated 429 rate limit with gsk_secret_token_leaked",
                retry_after=5.0,
            )
        else:
            findings = (
                [
                    SpecialistFinding(
                        issue="Low contrast on Sign In button label.",
                        category="contrast",
                        severity="high",
                        evidence="Screenshot shows white text on blue button at y=220.",
                        recommendation="Darken button background or increase contrast to 4.5:1.",
                        confidence=0.90,
                    )
                ]
                if name == "visual_design"
                else []
            )
            m.run.return_value = SpecialistAgentResult(
                agent_name=name,
                status="success",
                summary=f"{name} audit complete.",
                findings=findings,
                execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.02},
            )
        specs[name] = m

    rec = MagicMock()
    rec.consolidate.return_value = SpecialistAgentResult(
        agent_name="recommendation",
        status="success",
        summary="Prioritized 1 contrast fix.",
        findings=[
            SpecialistFinding(
                issue="Low contrast on Sign In button label.",
                category="contrast",
                severity="high",
                evidence="Visual design contrast check.",
                recommendation="Darken Sign In button background to meet WCAG AA contrast.",
                confidence=0.91,
            )
        ],
        execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.02},
    )
    return {"perception": perc, **specs, "recommendation": rec}


@pytest.fixture()
def fullstack_env(tmp_path: Path):
    """Spin up live FastAPI backend, Vite frontend, and local Playwright target site."""
    api_port = _free_port()
    vite_port = _free_port()

    cfg = Settings(
        llm_provider="groq",
        llm_api_key="gsk_e2e_dummy_key_999999",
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
        cors_origins=f"http://127.0.0.1:{vite_port},http://localhost:{vite_port}",
    )

    # Local target site for Scenario 2 Playwright inspection
    site_dir = tmp_path / "target_site"
    site_dir.mkdir()
    (site_dir / "index.html").write_text(
        """<!doctype html>
        <html lang="en"><head><title>E2E Target Storefront</title></head>
        <body>
          <nav><a href="/about.html">About</a></nav>
          <main><button id="info-btn" onclick="document.body.innerHTML += '<p>Loaded Info</p>'">More Info</button></main>
        </body></html>""",
        encoding="utf-8",
    )
    (site_dir / "about.html").write_text("<h1>About</h1>", encoding="utf-8")
    target_srv = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site_dir))
    )
    threading.Thread(target=target_srv.serve_forever, daemon=True).start()
    target_url = f"http://127.0.0.1:{target_srv.server_address[1]}/index.html"

    # Patch FastAPI CORS origins + settings override cleanly
    app.dependency_overrides[get_settings] = lambda: cfg
    # Also ensure CORSMiddleware accepts dynamic test port by temporarily updating allowed origins
    cors_middleware = next(
        (m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware"), None
    )
    orig_origins = list(cors_middleware.kwargs.get("allow_origins", [])) if cors_middleware else []
    if cors_middleware is not None:
        cors_middleware.kwargs["allow_origins"] = [
            *orig_origins,
            f"http://127.0.0.1:{vite_port}",
            f"http://localhost:{vite_port}",
        ]
        app.middleware_stack = app.build_middleware_stack()

    uv_config = uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="warning")
    uv_server = uvicorn.Server(uv_config)
    api_thread = threading.Thread(target=uv_server.run, daemon=True)
    api_thread.start()
    _wait_http_ready(f"http://127.0.0.1:{api_port}/health", timeout_s=15.0)

    vite_bin = FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js"
    node_exe = shutil.which("node") or "node"
    env = dict(os.environ)
    env["VITE_API_BASE_URL"] = f"http://127.0.0.1:{api_port}"
    env["VITE_MAX_IMAGE_SIZE_MB"] = "10"

    vite_proc = subprocess.Popen(
        [node_exe, str(vite_bin), "--host", "127.0.0.1", "--port", str(vite_port), "--strictPort"],
        cwd=str(FRONTEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_http_ready(f"http://127.0.0.1:{vite_port}/", timeout_s=25.0)
        yield {
            "frontend_url": f"http://127.0.0.1:{vite_port}",
            "api_url": f"http://127.0.0.1:{api_port}",
            "target_url": target_url,
            "tmp_path": tmp_path,
        }
    finally:
        vite_proc.terminate()
        try:
            vite_proc.wait(timeout=5)
        except Exception:
            vite_proc.kill()
        uv_server.should_exit = True
        api_thread.join(timeout=5)
        target_srv.shutdown()
        target_srv.server_close()
        app.dependency_overrides.clear()
        if cors_middleware is not None:
            cors_middleware.kwargs["allow_origins"] = orig_origins
            app.middleware_stack = app.build_middleware_stack()


def test_e2e_all_four_fullstack_scenarios(fullstack_env: dict[str, Any]) -> None:
    """Execute Scenarios 1, 2, 3, and 4 end-to-end in real Chromium Playwright."""
    frontend_url = fullstack_env["frontend_url"]
    target_url = fullstack_env["target_url"]
    tmp_path: Path = fullstack_env["tmp_path"]

    shot_file = _create_png(tmp_path / "e2e_login.png")
    bad_file = tmp_path / "invalid.txt"
    bad_file.write_text("not an image", encoding="utf-8")

    # Scenario 1 & 2 share normal mock agents; Scenario 3 toggles fail_usability
    fail_mode = {"flag": False}

    def _run_mocked_workflow(*args: Any, **kwargs: Any) -> dict[str, Any]:
        kwargs["agents"] = _build_mock_agents(fail_usability=fail_mode["flag"])
        from app.orchestration import analyze_screenshot

        return analyze_screenshot(*args, **kwargs)

    with patch("app.services.analysis_service.analyze_screenshot", side_effect=_run_mocked_workflow):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()

            try:
                # ── Scenario 4: Invalid Screenshot ─────────────────────────────────────
                page.goto(f"{frontend_url}/", wait_until="networkidle")
                page.get_by_role("link", name="New Analysis").first.click()
                page.wait_for_url("**/analyze")

                api_requests: list[str] = []
                page.on("request", lambda req: api_requests.append(req.url) if "/api/analyze" in req.url else None)

                page.locator("#screenshot-upload").set_input_files(str(bad_file))
                alert = page.get_by_role("alert")
                alert.wait_for(state="visible", timeout=5000)
                assert "Unsupported file format" in alert.inner_text()
                assert page.get_by_role("button", name="Start Analysis").is_disabled()
                assert len(api_requests) == 0

                # ── Scenario 1: Screenshot Only + Download JSON & HTML Reports ────────
                page.locator("#screenshot-upload").set_input_files(str(shot_file))
                page.get_by_text("e2e_login.png").wait_for(state="visible", timeout=5000)
                page.get_by_role("button", name="Start Analysis").click()

                page.wait_for_url("**/analyses/*", timeout=10000)
                # Wait for completed status badge and results rendering
                page.get_by_text("Low contrast on Sign In button label.").first.wait_for(
                    state="visible", timeout=20000
                )
                assert page.get_by_text("Validation & Quality Assurance Audit").is_visible()

                with page.expect_download(timeout=10000) as json_dl_info:
                    page.get_by_role("button", name="Download JSON").click()
                json_dl = json_dl_info.value
                json_path = tmp_path / "dl_report.json"
                json_dl.save_as(str(json_path))
                parsed_json = json.loads(json_path.read_text(encoding="utf-8"))
                assert parsed_json["report_version"] == "1.0.0"
                assert parsed_json["findings"][0]["issue"] == "Low contrast on Sign In button label."

                with page.expect_download(timeout=10000) as html_dl_info:
                    page.get_by_role("button", name="Download HTML").click()
                html_dl = html_dl_info.value
                html_path = tmp_path / "dl_report.html"
                html_dl.save_as(str(html_path))
                html_content = html_path.read_text(encoding="utf-8")
                assert "UI/UX Evaluation Report" in html_content
                assert "Low contrast on Sign In button label." in html_content

                # ── Scenario 2: Screenshot + Website URL (Real Playwright Browser Check) ─
                page.get_by_role("link", name="New Analysis").first.click()
                page.wait_for_url("**/analyze")
                page.locator("#screenshot-upload").set_input_files(str(shot_file))
                page.get_by_label(re.compile(r"Target Website URL", re.I)).fill(target_url)
                page.get_by_role("button", name="Start Analysis").click()

                page.wait_for_url("**/analyses/*", timeout=10000)
                page.get_by_role("tab", name=re.compile(r"Playwright Results", re.I)).wait_for(
                    state="visible", timeout=25000
                )
                page.get_by_role("tab", name=re.compile(r"Playwright Results", re.I)).click()
                page.get_by_text("E2E Target Storefront").wait_for(state="visible", timeout=10000)

                # Verify JSON report includes Playwright results
                with page.expect_download(timeout=10000) as json2_dl_info:
                    page.get_by_role("button", name="Download JSON").click()
                json2_path = tmp_path / "dl_report2.json"
                json2_dl_info.value.save_as(str(json2_path))
                parsed2 = json.loads(json2_path.read_text(encoding="utf-8"))
                assert parsed2["playwright_results"]["page_info"]["title"] == "E2E Target Storefront"

                # ── Scenario 3: AI API Failure Preserves Partial Results + Masks Secret ─
                fail_mode["flag"] = True
                page.get_by_role("link", name="New Analysis").first.click()
                page.wait_for_url("**/analyze")
                page.locator("#screenshot-upload").set_input_files(str(shot_file))
                page.get_by_role("button", name="Start Analysis").click()

                page.wait_for_url("**/analyses/*", timeout=10000)
                page.get_by_text(re.compile(r"Agent / Tool Warnings & Errors", re.I)).wait_for(
                    state="visible", timeout=20000
                )
                body_text = page.locator("body").inner_text()
                assert "rate_limit_error" in body_text
                assert "gsk_secret_token_leaked" not in body_text
                # Surviving Visual Design result still rendered
                assert "Low contrast on Sign In button label." in body_text

                # Verify History renders all 3 analyses
                page.get_by_role("link", name="Analysis History").click()
                page.wait_for_url("**/history")
                page.get_by_role("heading", name="Analysis History").wait_for(state="visible", timeout=5000)
                page.get_by_text("e2e_login.png").first.wait_for(state="visible", timeout=5000)
                assert page.locator("tbody tr").count() == 3
            finally:
                context.close()
                browser.close()
