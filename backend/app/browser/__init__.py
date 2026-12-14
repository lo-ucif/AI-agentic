"""Playwright browser automation package and unified browser analysis runner."""

from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from app.browser.browser_manager import BrowserConfig, BrowserManager, validate_url
from app.browser.console_monitor import ConsoleMonitor
from app.browser.form_tester import test_forms
from app.browser.interaction_simulator import (
    is_safe_interactive_label,
    simulate_safe_interactions,
)
from app.browser.navigation_tester import test_navigation
from app.browser.page_inspector import inspect_page
from app.browser.screenshot_capture import (
    capture_full_page,
    capture_initial,
    capture_interaction,
    capture_screenshot,
)
from app.core.config import Settings, get_settings


def run_browser_analysis(
    url: str,
    *,
    settings: Settings | None = None,
    config: BrowserConfig | None = None,
    capture_screenshots: bool = True,
    max_interactions: int = 5,
    max_links: int = 5,
    allow_same_origin_submit: bool = False,
) -> dict[str, Any]:
    """Execute complete Playwright inspection, interaction, form, nav, and console monitoring."""
    cfg = settings or get_settings()
    browser_cfg = config or BrowserConfig.from_settings(cfg)
    run_id = uuid4().hex[:12]
    started = time.perf_counter()

    validate_url(url)
    monitor = ConsoleMonitor()
    screenshots: list[dict[str, Any]] = []

    with BrowserManager(config=browser_cfg, settings=cfg) as manager:
        monitor.attach(manager.page)
        nav_info = manager.navigate(url)

        if capture_screenshots:
            screenshots.append(capture_initial(manager.page, run_id=run_id, settings=cfg))
            screenshots.append(capture_full_page(manager.page, run_id=run_id, settings=cfg))

        inspection = inspect_page(manager.page, load_status=nav_info.get("status_code"))
        nav_results = test_navigation(
            manager.page,
            inspection["elements"],
            max_internal_links=max_links,
        )
        form_results = test_forms(
            manager.page,
            allow_same_origin_submit=allow_same_origin_submit,
        )
        interactions, interaction_shots = simulate_safe_interactions(
            manager.page,
            inspection["elements"],
            max_interactions=max_interactions,
            capture_screenshots=capture_screenshots,
            run_id=run_id,
            settings=cfg,
        )
        screenshots.extend(interaction_shots)

    elapsed = round(time.perf_counter() - started, 4)
    monitor_summary = monitor.get_summary()

    return {
        "status": "success",
        "page_info": inspection["page_info"],
        "elements": inspection["elements"],
        "interactions": interactions,
        "navigation_results": nav_results,
        "form_results": form_results,
        "console_errors": monitor_summary["console_errors"],
        "network_errors": monitor_summary["network_errors"],
        "screenshots": screenshots,
        "execution_metadata": {
            "browser_type": browser_cfg.browser_type,
            "headless": browser_cfg.headless,
            "execution_time": max(0.0, elapsed),
        },
    }


__all__ = [
    "BrowserConfig",
    "BrowserManager",
    "ConsoleMonitor",
    "capture_full_page",
    "capture_initial",
    "capture_interaction",
    "capture_screenshot",
    "inspect_page",
    "is_safe_interactive_label",
    "run_browser_analysis",
    "simulate_safe_interactions",
    "test_forms",
    "test_navigation",
    "validate_url",
]
