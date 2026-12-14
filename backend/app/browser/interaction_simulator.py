"""Safe, non-destructive UI interaction simulator for Playwright pages."""

from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError, Page

from app.browser.screenshot_capture import capture_interaction
from app.core.config import Settings

_DESTRUCTIVE_KEYWORDS: tuple[str, ...] = (
    "delete",
    "remove",
    "destroy",
    "erase",
    "pay",
    "purchase",
    "checkout",
    "buy",
    "confirm order",
    "place order",
    "submit payment",
    "unsubscribe",
    "deactivate",
    "close account",
    "logout",
    "log out",
    "sign out",
    "transfer",
    "reset password",
)


def is_safe_interactive_label(label: str | None) -> bool:
    """Reject elements whose label suggests destructive or irreversible actions."""
    if not label:
        return True
    lowered = label.strip().lower()
    return not any(keyword in lowered for keyword in _DESTRUCTIVE_KEYWORDS)


def _page_snapshot(page: Page) -> dict[str, Any]:
    """Capture lightweight DOM state summary for detecting visible changes after an action."""
    return page.evaluate(
        """() => ({
            url: window.location.href,
            title: document.title,
            textLen: (document.body?.innerText || '').length,
            textHash: (document.body?.innerText || '').slice(0, 500),
        })"""
    )


def simulate_safe_interactions(
    page: Page,
    elements: dict[str, list[dict[str, Any]]],
    *,
    max_interactions: int = 5,
    capture_screenshots: bool = False,
    run_id: str = "run",
    screenshot_dir: Path | None = None,
    settings: Settings | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Safely hover/click visible non-destructive buttons and observe page reactions."""
    interactions: list[dict[str, Any]] = []
    screenshots: list[dict[str, Any]] = []
    start_url = page.url

    buttons = elements.get("buttons", [])
    executed = 0

    for idx, btn in enumerate(buttons):
        if executed >= max_interactions:
            break

        label = btn.get("accessible_name") or btn.get("text_content") or btn.get("selector") or f"button_{idx}"
        selector = btn.get("selector")
        visible = bool(btn.get("visible", False))
        enabled = bool(btn.get("enabled", True))
        attrs = btn.get("attributes") or {}

        if not visible:
            continue

        if not enabled:
            interactions.append(
                {
                    "element": label,
                    "selector": selector,
                    "action": "inspect",
                    "status": "skipped_disabled",
                    "evidence_status": "potential_issue",
                    "observation": "Button is visible but disabled; check if disabled reason is clear.",
                }
            )
            continue

        if not is_safe_interactive_label(label) or attrs.get("type") == "submit":
            interactions.append(
                {
                    "element": label,
                    "selector": selector,
                    "action": "skip",
                    "status": "skipped_safety",
                    "evidence_status": "unable_to_verify",
                    "observation": "Skipped form submission or potentially sensitive action for safety.",
                }
            )
            continue

        if not selector:
            continue

        locator = page.locator(selector).first
        executed += 1
        try:
            before = _page_snapshot(page)
            locator.hover(timeout=3000)
            locator.click(timeout=3000)
            page.wait_for_timeout(100)
            after = _page_snapshot(page)

            now_visible = locator.is_visible() if after["url"] == before["url"] else False
            now_enabled = locator.is_enabled() if now_visible else False

            url_changed = after["url"] != before["url"]
            dom_changed = (
                after["textLen"] != before["textLen"]
                or after["textHash"] != before["textHash"]
                or after["title"] != before["title"]
            )
            state_changed = (not now_visible) or (not now_enabled)

            if url_changed:
                observation = f"Navigated from {before['url']} to {after['url']}."
                status = "success"
                evidence_status = "confirmed"
            elif dom_changed or state_changed:
                details = []
                if dom_changed:
                    details.append("page content updated")
                if not now_visible:
                    details.append("element became hidden")
                elif not now_enabled:
                    details.append("element became disabled")
                observation = f"Element responded: {', '.join(details)}."
                status = "success"
                evidence_status = "confirmed"
            else:
                observation = (
                    "Click succeeded without observable URL or visible text change; "
                    "may rely on async/background behavior."
                )
                status = "no_observable_change"
                evidence_status = "potential_issue"

            interactions.append(
                {
                    "element": label,
                    "selector": selector,
                    "action": "click",
                    "status": status,
                    "evidence_status": evidence_status,
                    "observation": observation,
                    "before_url": before["url"],
                    "after_url": after["url"],
                }
            )

            if capture_screenshots:
                screenshots.append(
                    capture_interaction(
                        page,
                        run_id=run_id,
                        label=f"btn_{idx}",
                        output_dir=screenshot_dir,
                        settings=settings,
                    )
                )

            if url_changed and page.url != start_url:
                page.goto(start_url, wait_until="domcontentloaded")

        except PlaywrightError as exc:
            interactions.append(
                {
                    "element": label,
                    "selector": selector,
                    "action": "click",
                    "status": "error",
                    "evidence_status": "unable_to_verify",
                    "observation": f"Automated interaction did not complete: {exc}",
                }
            )

    return interactions, screenshots
