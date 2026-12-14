"""Unit and LangGraph integration tests for Phase 09 Playwright browser simulation."""

from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time
from typing import Any
from unittest.mock import MagicMock

from PIL import Image, ImageDraw, ImageFont
import pytest

import app.browser as browser_pkg
from app.browser import (
    BrowserConfig,
    BrowserManager,
    ConsoleMonitor,
    capture_full_page,
    capture_initial,
    inspect_page,
    run_browser_analysis,
    simulate_safe_interactions,
    validate_url,
)
from app.core.config import Settings
from app.core.exceptions import (
    BrowserInvalidURLError,
    BrowserTimeoutError,
)
from app.orchestration import SPECIALIST_AGENT_NAMES, analyze_screenshot
from app.schemas.perception import PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentResult

_MAIN_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Local Test App</title></head>
<body>
  <nav>
    <a href="/about">About</a>
    <a href="/broken-page">Broken Link</a>
    <a href="#">Placeholder</a>
    <a href="https://external.example.com/docs">External Docs</a>
  </nav>
  <main>
    <h1>Welcome Test UI</h1>
    <button id="toggle-btn" type="button" onclick="document.getElementById('status-msg').innerText='Clicked OK'">Show Status</button>
    <button id="disabled-btn" type="button" disabled>Disabled Action</button>
    <button id="delete-btn" type="button">Delete Account</button>
    <div id="status-msg">Idle</div>

    <form id="contact-form" action="/submit" method="post">
      <label for="email-input">Email</label>
      <input id="email-input" name="email" type="email" required placeholder="you@example.com" />
      <input id="unlabeled-note" name="note" type="text" placeholder="Optional note" />
      <input id="secret-pass" name="password" type="password" value="RealSecret123" />
      <button type="submit">Send</button>
    </form>
  </main>
</body>
</html>
"""

_ERRORS_HTML = """<!doctype html>
<html>
<head><title>Errors Page</title></head>
<body>
  <img src="/missing-asset.png" alt="missing" />
  <script>
    console.error("Sample JS console error");
    console.warn("Sample JS console warning");
    setTimeout(() => { throw new Error("Uncaught test exception"); }, 10);
  </script>
</body>
</html>
"""


class _LocalTestHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            body = _MAIN_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/about":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html><title>About</title><body>About Page</body></html>")
        elif self.path == "/errors":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(_ERRORS_HTML.encode("utf-8"))
        elif self.path == "/slow":
            time.sleep(1.2)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Slow response")
        elif self.path == "/broken-page" or self.path == "/missing-asset.png":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")
        else:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"Server Error")

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture(scope="module")
def local_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalTestHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "llm_provider": "groq",
        "llm_api_key": "gsk_dummy_test_key_123456",
        "llm_base_url": "https://api.groq.com/openai/v1",
        "llm_model": "openai/gpt-oss-20b",
        "ocr_default_language": "eng",
        "upload_dir": str(tmp_path / "uploads"),
        "processed_dir": str(tmp_path / "processed"),
        "annotated_dir": str(tmp_path / "annotated"),
        "ocr_dir": str(tmp_path / "ocr"),
        "perception_dir": str(tmp_path / "perception"),
        "browser_screenshots_dir": str(tmp_path / "browser_screenshots"),
        "browser_headless": True,
        "browser_timeout_ms": 5000,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_test_png(path: Path) -> Path:
    img = Image.new("RGB", (640, 320), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 40), "Welcome Test UI", fill=(0, 0, 0), font=ImageFont.load_default(size=28))
    img.save(path, format="PNG")
    return path


def test_browser_initialization_navigation_inspection_and_cleanup(
    local_server: str,
    tmp_path: Path,
) -> None:
    """1, 2, 3, 9 & 12. Verify BrowserManager lifecycle, DOM inspection, screenshots, and cleanup."""
    cfg = _make_settings(tmp_path)
    browser_cfg = BrowserConfig(headless=True, timeout=5000, viewport_width=1024, viewport_height=640)

    manager = BrowserManager(config=browser_cfg, settings=cfg)
    with manager:
        nav = manager.navigate(f"{local_server}/")
        assert nav["status_code"] == 200
        assert nav["title"] == "Local Test App"

        inspection = inspect_page(manager.page, load_status=nav["status_code"])
        assert inspection["page_info"]["viewport"] == {"width": 1024, "height": 640}
        assert len(inspection["elements"]["buttons"]) >= 3
        assert len(inspection["elements"]["links"]) == 4
        assert len(inspection["elements"]["forms"]) == 1

        # Password input values must never be captured
        pw_inputs = [
            i for i in inspection["elements"]["inputs"]
            if i["attributes"].get("type") == "password"
        ]
        assert len(pw_inputs) == 1
        assert pw_inputs[0]["attributes"].get("sensitive") is True
        assert "RealSecret123" not in str(inspection)

        shot1 = capture_initial(manager.page, run_id="test1", settings=cfg)
        shot2 = capture_full_page(manager.page, run_id="test1", settings=cfg)
        assert Path(shot1["path"]).is_file()
        assert Path(shot2["path"]).is_file()
        assert shot1["filename"] != shot2["filename"]

    assert manager.is_closed is True


def test_interactions_navigation_and_form_validation(
    local_server: str,
    tmp_path: Path,
) -> None:
    """4, 5 & 6. Verify button clicks, safety guards, link checks, and form validation."""
    cfg = _make_settings(tmp_path)
    with BrowserManager(settings=cfg) as manager:
        manager.navigate(f"{local_server}/")
        inspection = inspect_page(manager.page, load_status=200)

        interactions, _ = simulate_safe_interactions(
            manager.page,
            inspection["elements"],
            max_interactions=5,
            settings=cfg,
        )
        statuses_by_el = {item["element"]: item for item in interactions}
        assert statuses_by_el["Show Status"]["status"] == "success"
        assert statuses_by_el["Show Status"]["evidence_status"] == "confirmed"
        assert statuses_by_el["Disabled Action"]["status"] == "skipped_disabled"
        assert statuses_by_el["Delete Account"]["status"] == "skipped_safety"

        nav_results = browser_pkg.test_navigation(manager.page, inspection["elements"])
        nav_by_label = {item["label"]: item for item in nav_results}
        assert nav_by_label["About"]["status"] == "ok"
        assert nav_by_label["Broken Link"]["status"] == "broken"
        assert nav_by_label["Broken Link"]["http_status"] == 404
        assert nav_by_label["Placeholder"]["status"] == "missing_destination"
        assert nav_by_label["External Docs"]["status"] == "skipped_external"

        form_results = browser_pkg.test_forms(manager.page)
        assert len(form_results) == 1
        form = form_results[0]
        assert form["checks"]["empty_required_tested"] is True
        assert form["checks"]["invalid_email_tested"] is True
        assert form["checks"]["dummy_valid_input_tested"] is True
        assert form["checks"]["client_validation_detected"] is True
        assert any("no accessible label" in issue["issue"].lower() for issue in form["issues"])


def test_console_and_network_error_collection(
    local_server: str,
    tmp_path: Path,
) -> None:
    """7 & 8. Verify ConsoleMonitor captures console errors, uncaught errors, and HTTP 404s."""
    cfg = _make_settings(tmp_path)
    monitor = ConsoleMonitor()

    with BrowserManager(settings=cfg) as manager:
        monitor.attach(manager.page)
        manager.navigate(f"{local_server}/errors")
        manager.page.wait_for_timeout(150)

    summary = monitor.get_summary()
    types = {item["type"] for item in summary["console_errors"]}
    assert "console_error" in types
    assert "console_warning" in types
    assert "uncaught_exception" in types
    assert any(err["status"] == 404 for err in summary["network_errors"])


def test_invalid_url_timeout_and_cleanup(
    local_server: str,
    tmp_path: Path,
) -> None:
    """10, 11 & 12. Verify invalid URLs, navigation timeout, and cleanup on failure."""
    for bad_url in ("", "not-a-url", "file:///etc/passwd", "javascript:alert(1)"):
        with pytest.raises(BrowserInvalidURLError):
            validate_url(bad_url)

    cfg = _make_settings(tmp_path, browser_timeout_ms=300)
    manager = BrowserManager(settings=cfg)
    with pytest.raises(BrowserTimeoutError):
        with manager:
            manager.navigate(f"{local_server}/slow")
    assert manager.is_closed is True


def _mock_agents_for_langgraph(captured_rec: list[Any] | None = None) -> dict[str, Any]:
    perc = MagicMock()
    perc.run.return_value = PerceptionResult(
        agent_name="perception",
        status="success",
        image_id="lg-test",
        interface_description="Test UI",
    )

    specs: dict[str, Any] = {}
    for name in SPECIALIST_AGENT_NAMES:
        m = MagicMock()
        m.run.return_value = SpecialistAgentResult(
            agent_name=name,
            status="success",
            summary=f"{name} ok",
            findings=[],
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
        )
        specs[name] = m

    rec = MagicMock()

    def _consolidate(results: list[Any], **kwargs: Any) -> SpecialistAgentResult:
        if captured_rec is not None:
            captured_rec.append((results, kwargs))
        return SpecialistAgentResult(
            agent_name="recommendation",
            status="success",
            summary="Consolidated",
            findings=[],
            execution_metadata={"model": "openai/gpt-oss-20b", "execution_time": 0.01},
        )

    rec.consolidate.side_effect = _consolidate
    return {"perception": perc, **specs, "recommendation": rec}


def test_langgraph_screenshot_only_mode_skips_browser(tmp_path: Path) -> None:
    """13 & 14. Verify Mode A (screenshot-only) skips Playwright without requiring a URL."""
    shot = _create_test_png(tmp_path / "shot.png")
    browser_mock = MagicMock()
    agents = {**_mock_agents_for_langgraph(), "browser": browser_mock}

    result = analyze_screenshot(shot, agents=agents, settings=_make_settings(tmp_path))

    assert result["status"] == "success"
    assert result["execution_metadata"]["mode"] == "screenshot_only"
    assert result["execution_metadata"]["browser"] == "skipped"
    assert result["browser_analysis"] is None
    browser_mock.assert_not_called()


def test_langgraph_screenshot_plus_url_mode_runs_real_playwright(
    local_server: str,
    tmp_path: Path,
) -> None:
    """13 & 15. Verify Mode B runs real Playwright and passes browser evidence to Recommendation."""
    shot = _create_test_png(tmp_path / "shot_url.png")
    captured_rec: list[Any] = []
    agents = _mock_agents_for_langgraph(captured_rec)
    cfg = _make_settings(tmp_path)

    result = analyze_screenshot(
        shot,
        website_url=f"{local_server}/",
        browser_options={"capture_screenshots": True, "max_interactions": 3, "max_links": 3},
        agents=agents,
        settings=cfg,
    )

    assert result["status"] == "success"
    assert result["execution_metadata"]["mode"] == "screenshot_and_url"
    assert result["execution_metadata"]["browser"] == "success"
    assert result["execution_metadata"]["agents"]["browser"] == "success"
    assert result["browser_analysis"]["page_info"]["title"] == "Local Test App"
    assert len(result["browser_analysis"]["screenshots"]) >= 2

    # RecommendationAgent received browser_analysis alongside specialist results
    rec_context = captured_rec[0][1]["screenshot_context"]
    assert "browser_analysis" in rec_context.extra_context
    assert rec_context.extra_context["browser_analysis"]["status"] == "success"


def test_langgraph_playwright_failure_preserves_screenshot_results(
    tmp_path: Path,
) -> None:
    """16. Verify Playwright failure preserves all successful screenshot results."""
    shot = _create_test_png(tmp_path / "shot_fail_browser.png")
    failing_browser = MagicMock(side_effect=BrowserTimeoutError("Site timed out"))
    agents = {**_mock_agents_for_langgraph(), "browser": failing_browser}

    result = analyze_screenshot(
        shot,
        website_url="https://example.invalid",
        agents=agents,
        settings=_make_settings(tmp_path),
    )

    assert result["status"] == "partial_success"
    assert result["execution_metadata"]["agents"]["browser"] == "failed"
    assert result["execution_metadata"]["agents"]["recommendation"] == "success"
    assert result["browser_analysis"] is None
    for name in SPECIALIST_AGENT_NAMES:
        assert result["specialist_results"][name]["status"] == "success"
    assert any(err["error_code"] == "browser_timeout" for err in result["errors"])


def test_run_browser_analysis_end_to_end(local_server: str, tmp_path: Path) -> None:
    """Verify run_browser_analysis returns complete Section 11 JSON schema."""
    cfg = _make_settings(tmp_path)
    out = run_browser_analysis(f"{local_server}/", settings=cfg)

    assert out["status"] == "success"
    assert out["page_info"]["title"] == "Local Test App"
    assert set(out["elements"].keys()) >= {"buttons", "links", "inputs", "forms"}
    assert len(out["interactions"]) >= 1
    assert len(out["navigation_results"]) >= 1
    assert len(out["form_results"]) == 1
    assert len(out["screenshots"]) >= 2
    assert out["execution_metadata"]["execution_time"] >= 0.0
