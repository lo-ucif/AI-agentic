"""Playwright screenshot capture utilities saved with unique filenames."""

from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from playwright.sync_api import Page

from app.core.config import Settings, get_settings

_SAFE_LABEL_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _build_screenshot_path(
    output_dir: Path,
    run_id: str,
    label: str,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_label = _SAFE_LABEL_RE.sub("_", label).strip("_") or "capture"
    filename = f"{run_id}_{safe_label}_{uuid4().hex[:8]}.png"
    return (output_dir.resolve() / filename).resolve()


def capture_screenshot(
    page: Page,
    *,
    run_id: str,
    label: str = "initial",
    full_page: bool = False,
    output_dir: Path | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Capture a viewport or full-page screenshot under a unique filename."""
    cfg = settings or get_settings()
    target_dir = output_dir or cfg.get_browser_screenshots_dir()
    file_path = _build_screenshot_path(target_dir, run_id, label)

    page.screenshot(path=str(file_path), full_page=full_page)
    return {
        "label": label,
        "filename": file_path.name,
        "path": str(file_path),
        "full_page": full_page,
        "url": page.url,
    }


def capture_initial(
    page: Page,
    *,
    run_id: str,
    output_dir: Path | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Capture the initial viewport screenshot after page load."""
    return capture_screenshot(
        page,
        run_id=run_id,
        label="initial",
        full_page=False,
        output_dir=output_dir,
        settings=settings,
    )


def capture_full_page(
    page: Page,
    *,
    run_id: str,
    output_dir: Path | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Capture a full-page scrollable screenshot."""
    return capture_screenshot(
        page,
        run_id=run_id,
        label="full_page",
        full_page=True,
        output_dir=output_dir,
        settings=settings,
    )


def capture_interaction(
    page: Page,
    *,
    run_id: str,
    label: str,
    output_dir: Path | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Capture a screenshot after a safe interaction or navigation step."""
    return capture_screenshot(
        page,
        run_id=run_id,
        label=f"after_{label}",
        full_page=False,
        output_dir=output_dir,
        settings=settings,
    )
