"""Playwright console, uncaught page exception, and network error monitor."""

from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import ConsoleMessage, Page, Request, Response


def _sanitize_url(raw_url: str) -> str:
    """Strip query strings and fragments so tokens in URLs are never logged."""
    parsed = urlparse(raw_url)
    if not parsed.scheme or not parsed.netloc:
        return raw_url.split("?")[0]
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


class ConsoleMonitor:
    """Captures JS console errors/warnings, uncaught exceptions, and failed HTTP requests."""

    def __init__(self) -> None:
        self.console_errors: list[dict[str, Any]] = []
        self.network_errors: list[dict[str, Any]] = []

    def attach(self, page: Page) -> None:
        """Register safe read-only event listeners on the Playwright page."""
        page.on("console", self._on_console)
        page.on("pageerror", self._on_page_error)
        page.on("requestfailed", self._on_request_failed)
        page.on("response", self._on_response)

    def _on_console(self, msg: ConsoleMessage) -> None:
        msg_type = (msg.type or "").lower()
        if msg_type not in {"error", "warning"}:
            return
        severity = "medium" if msg_type == "error" else "low"
        self.console_errors.append(
            {
                "type": f"console_{msg_type}",
                "severity": severity,
                "message": msg.text,
            }
        )

    def _on_page_error(self, error: Exception) -> None:
        self.console_errors.append(
            {
                "type": "uncaught_exception",
                "severity": "high",
                "message": str(error),
            }
        )

    def _on_request_failed(self, request: Request) -> None:
        self.network_errors.append(
            {
                "type": "request_failed",
                "severity": "high",
                "url": _sanitize_url(request.url),
                "method": request.method,
                "resource_type": request.resource_type,
                "status": None,
                "failure": request.failure,
            }
        )

    def _on_response(self, response: Response) -> None:
        if response.status < 400:
            return
        severity = "high" if response.status >= 500 else "medium"
        self.network_errors.append(
            {
                "type": "http_error",
                "severity": severity,
                "url": _sanitize_url(response.url),
                "method": response.request.method,
                "resource_type": response.request.resource_type,
                "status": response.status,
                "status_text": response.status_text,
            }
        )

    def get_summary(self) -> dict[str, Any]:
        """Return captured console and network errors without headers, cookies, or tokens."""
        return {
            "console_errors": list(self.console_errors),
            "network_errors": list(self.network_errors),
        }
