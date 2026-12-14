"""Navigation menu and internal/external link verification via Playwright."""

from typing import Any
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError, Page


def test_navigation(
    page: Page,
    elements: dict[str, list[dict[str, Any]]],
    *,
    max_internal_links: int = 5,
) -> list[dict[str, Any]]:
    """Analyze navigation links, broken destinations, redirects, and external links safely."""
    base_url = page.url
    base_parsed = urlparse(base_url)
    links = elements.get("links", [])

    results: list[dict[str, Any]] = []
    checked_internal = 0

    for link in links:
        label = link.get("accessible_name") or link.get("text_content") or link.get("selector") or "link"
        attrs = link.get("attributes") or {}
        raw_href = attrs.get("href")

        if raw_href is None or not str(raw_href).strip() or str(raw_href).strip() == "#":
            results.append(
                {
                    "label": label,
                    "href": raw_href,
                    "destination_type": "invalid_or_placeholder",
                    "status": "missing_destination",
                    "evidence_status": "potential_issue",
                    "observation": "Link has missing or '#' placeholder href destination.",
                }
            )
            continue

        href_str = str(raw_href).strip()
        if href_str.lower().startswith("javascript:"):
            results.append(
                {
                    "label": label,
                    "href": "javascript:...",
                    "destination_type": "javascript_uri",
                    "status": "non_navigable_href",
                    "evidence_status": "potential_issue",
                    "observation": "Link uses javascript: URI instead of a standard URL destination.",
                }
            )
            continue

        resolved = urljoin(base_url, href_str)
        parsed = urlparse(resolved)

        if parsed.scheme.lower() not in {"http", "https"}:
            results.append(
                {
                    "label": label,
                    "href": resolved,
                    "destination_type": parsed.scheme.lower() or "other",
                    "status": "non_http_link",
                    "evidence_status": "unable_to_verify",
                    "observation": "Non-HTTP(S) link scheme was not fetched.",
                }
            )
            continue

        if parsed.netloc != base_parsed.netloc:
            results.append(
                {
                    "label": label,
                    "href": f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
                    "destination_type": "external",
                    "status": "skipped_external",
                    "evidence_status": "unable_to_verify",
                    "observation": "External destination recorded without automatic off-origin traversal.",
                }
            )
            continue

        if checked_internal >= max_internal_links:
            continue
        checked_internal += 1

        try:
            resp = page.context.request.get(resolved, timeout=5000)
            final_url = resp.url
            redirected = final_url.rstrip("/") != resolved.rstrip("/")

            if resp.status >= 400:
                results.append(
                    {
                        "label": label,
                        "href": resolved,
                        "final_url": final_url,
                        "http_status": resp.status,
                        "destination_type": "internal",
                        "status": "broken",
                        "evidence_status": "confirmed",
                        "observation": f"Internal link returned HTTP {resp.status}.",
                    }
                )
            else:
                results.append(
                    {
                        "label": label,
                        "href": resolved,
                        "final_url": final_url,
                        "http_status": resp.status,
                        "redirected": redirected,
                        "destination_type": "internal",
                        "status": "redirected" if redirected else "ok",
                        "evidence_status": "potential_issue" if redirected else "confirmed",
                        "observation": (
                            f"Link redirected to {final_url}."
                            if redirected
                            else f"Internal link resolved with HTTP {resp.status}."
                        ),
                    }
                )
        except PlaywrightError as exc:
            results.append(
                {
                    "label": label,
                    "href": resolved,
                    "destination_type": "internal",
                    "status": "error",
                    "evidence_status": "unable_to_verify",
                    "observation": f"Failed to verify internal link: {exc}",
                }
            )

    return results
