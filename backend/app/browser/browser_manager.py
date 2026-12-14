"""Playwright browser lifecycle, URL validation, and navigation management."""

from dataclasses import dataclass
import logging
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    BrowserError,
    BrowserInvalidURLError,
    BrowserNavigationError,
    BrowserTimeoutError,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class BrowserConfig:
    """Configurable Playwright browser options."""

    browser_type: str = "chromium"
    headless: bool = True
    timeout: int = 15000
    viewport_width: int = 1280
    viewport_height: int = 720

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "BrowserConfig":
        """Create a BrowserConfig from application Settings."""
        cfg = settings or get_settings()
        return cls(
            browser_type=cfg.browser_type,
            headless=cfg.browser_headless,
            timeout=cfg.browser_timeout_ms,
            viewport_width=cfg.browser_viewport_width,
            viewport_height=cfg.browser_viewport_height,
        )


def validate_url(url: str) -> str:
    """Validate that a target URL is a well-formed HTTP or HTTPS URL."""
    if not isinstance(url, str) or not url.strip():
        raise BrowserInvalidURLError("Website URL must not be empty.")

    cleaned = url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise BrowserInvalidURLError("Website URL must not contain whitespace.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise BrowserInvalidURLError(
            f"Invalid URL '{cleaned}'. Only http:// and https:// URLs are supported."
        )
    return cleaned


class BrowserManager:
    """Context manager handling Playwright startup, navigation, and guaranteed cleanup."""

    def __init__(
        self,
        config: BrowserConfig | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.config = config or BrowserConfig.from_settings(settings)
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self.is_closed: bool = False

    @property
    def page(self) -> Page:
        """Return the active Playwright Page, ensuring browser is started."""
        if self._page is None:
            raise BrowserError("BrowserManager has not been started. Use 'with BrowserManager()'.")
        return self._page

    @property
    def context(self) -> BrowserContext:
        """Return the active Playwright BrowserContext."""
        if self._context is None:
            raise BrowserError("BrowserManager context has not been started.")
        return self._context

    def start(self) -> Page:
        """Launch Playwright browser, create context and page, and configure timeouts."""
        if self._page is not None:
            return self._page

        self.is_closed = False
        try:
            self._playwright = sync_playwright().start()
            launcher = getattr(self._playwright, self.config.browser_type, None)
            if launcher is None:
                raise BrowserError(f"Unsupported browser_type: {self.config.browser_type}")

            self._browser = launcher.launch(headless=self.config.headless)
            self._context = self._browser.new_context(
                viewport={
                    "width": self.config.viewport_width,
                    "height": self.config.viewport_height,
                }
            )
            self._context.set_default_timeout(self.config.timeout)
            self._context.set_default_navigation_timeout(self.config.timeout)
            self._page = self._context.new_page()
            logger.info(
                "Playwright browser started: type=%s headless=%s viewport=%dx%d",
                self.config.browser_type,
                self.config.headless,
                self.config.viewport_width,
                self.config.viewport_height,
            )
            return self._page
        except Exception:
            self.close()
            raise

    def navigate(self, url: str) -> dict[str, Any]:
        """Validate URL and navigate the active page safely within configured timeout."""
        target_url = validate_url(url)
        page = self.page

        try:
            response = page.goto(
                target_url,
                wait_until="domcontentloaded",
                timeout=self.config.timeout,
            )
        except PlaywrightTimeoutError as exc:
            logger.warning("Browser navigation timed out: url=%s timeout_ms=%d", target_url, self.config.timeout)
            raise BrowserTimeoutError(
                f"Navigation to '{target_url}' timed out after {self.config.timeout} ms."
            ) from exc
        except PlaywrightError as exc:
            logger.warning("Browser navigation error: url=%s", target_url)
            raise BrowserNavigationError(
                f"Failed to navigate to '{target_url}': {exc}"
            ) from exc

        status_code = response.status if response is not None else None
        ok = response.ok if response is not None else True

        return {
            "requested_url": target_url,
            "url": page.url,
            "title": page.title(),
            "status_code": status_code,
            "ok": ok,
        }

    def close(self) -> None:
        """Close page, context, browser, and Playwright resources safely."""
        for resource_name in ("_page", "_context", "_browser"):
            resource = getattr(self, resource_name, None)
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass
                setattr(self, resource_name, None)

        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

        self.is_closed = True

    def __enter__(self) -> "BrowserManager":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()
