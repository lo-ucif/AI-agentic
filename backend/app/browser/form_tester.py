"""Safe, dummy-data form inspection and client-side validation tester."""

from typing import Any
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError, Page

from app.browser.interaction_simulator import is_safe_interactive_label


def _is_external_action(page_url: str, action: str | None) -> bool:
    """Return True if a form action targets a different origin."""
    if not action or action.strip() in {"", "#"}:
        return False
    resolved = urljoin(page_url, action)
    return urlparse(resolved).netloc != urlparse(page_url).netloc


def test_forms(
    page: Page,
    *,
    allow_same_origin_submit: bool = False,
) -> list[dict[str, Any]]:
    """Inspect forms and test validation behavior using dummy data only."""
    forms_data: list[dict[str, Any]] = page.evaluate(
        """() => {
            return Array.from(document.querySelectorAll('form')).slice(0, 10).map((form, fIdx) => {
                const selector = form.id ? `#${CSS.escape(form.id)}` : `form:nth-of-type(${fIdx + 1})`;
                const fields = Array.from(form.querySelectorAll('input, textarea, select')).filter(el => {
                    const t = (el.getAttribute('type') || '').toLowerCase();
                    return !['hidden', 'submit', 'button', 'reset'].includes(t);
                }).map((el, iIdx) => {
                    const tag = el.tagName.toLowerCase();
                    const fType = (el.getAttribute('type') || tag).toLowerCase();
                    const id = el.id || null;
                    const name = el.getAttribute('name') || null;
                    const placeholder = el.getAttribute('placeholder') || null;
                    let label = el.getAttribute('aria-label') || null;
                    if (!label && id) {
                        const lbl = document.querySelector(`label[for="${CSS.escape(id)}"]`);
                        if (lbl) label = lbl.textContent.trim();
                    }
                    if (!label) {
                        const parentLbl = el.closest('label');
                        if (parentLbl) label = parentLbl.textContent.trim();
                    }
                    const fieldSelector = id
                        ? `${selector} #${CSS.escape(id)}`
                        : (name ? `${selector} ${tag}[name="${name}"]` : `${selector} ${tag}:nth-of-type(${iIdx + 1})`);
                    return {
                        selector: fieldSelector,
                        tag,
                        type: fType,
                        name,
                        label,
                        placeholder,
                        required: el.hasAttribute('required') || el.getAttribute('aria-required') === 'true',
                    };
                });

                const submitBtn = form.querySelector('button[type="submit"], input[type="submit"], button:not([type])');
                return {
                    selector,
                    action: form.getAttribute('action'),
                    method: (form.getAttribute('method') || 'get').toLowerCase(),
                    has_submit_button: Boolean(submitBtn),
                    submit_disabled: submitBtn ? (submitBtn.disabled || submitBtn.getAttribute('aria-disabled') === 'true') : false,
                    submit_label: submitBtn ? ((submitBtn.innerText || submitBtn.value || '').trim() || null) : null,
                    fields,
                };
            });
        }"""
    )

    results: list[dict[str, Any]] = []

    for form in forms_data:
        selector = form["selector"]
        issues: list[dict[str, str]] = []
        checks: dict[str, Any] = {
            "empty_required_tested": False,
            "invalid_email_tested": False,
            "dummy_valid_input_tested": False,
            "client_validation_detected": False,
            "visible_error_messages": [],
        }

        if not form["has_submit_button"]:
            issues.append(
                {
                    "issue": "Form has no identifiable submit button.",
                    "evidence_status": "confirmed",
                }
            )
        elif form["submit_disabled"]:
            issues.append(
                {
                    "issue": "Form submit button is disabled on initial load.",
                    "evidence_status": "potential_issue",
                }
            )

        fields = form["fields"]
        for f in fields:
            if not f["label"]:
                issues.append(
                    {
                        "issue": f"Input field '{f['name'] or f['selector']}' has no accessible label.",
                        "evidence_status": "confirmed",
                    }
                )

        is_external = _is_external_action(page.url, form.get("action"))
        safe_submit_label = is_safe_interactive_label(form.get("submit_label"))

        try:
            # 1. Check empty required fields via DOM Constraint Validation API (non-destructive)
            required_fields = [f for f in fields if f["required"]]
            if required_fields:
                checks["empty_required_tested"] = True
                empty_valid = page.evaluate(
                    """(sel) => {
                        const form = document.querySelector(sel);
                        return form ? form.checkValidity() : true;
                    }""",
                    selector,
                )
                if not empty_valid:
                    checks["client_validation_detected"] = True
            elif fields:
                checks["empty_required_tested"] = True
                issues.append(
                    {
                        "issue": "Form fields lack HTML 'required' attributes.",
                        "evidence_status": "potential_issue",
                    }
                )

            # 2. Check invalid email format using dummy string (non-personal)
            email_fields = [f for f in fields if f["type"] == "email"]
            for ef in email_fields:
                checks["invalid_email_tested"] = True
                loc = page.locator(ef["selector"]).first
                loc.fill("invalid-email")
                email_ok = loc.evaluate("el => el.checkValidity()")
                if not email_ok:
                    checks["client_validation_detected"] = True
                else:
                    issues.append(
                        {
                            "issue": f"Email field '{ef['name'] or ef['selector']}' accepted invalid email format.",
                            "evidence_status": "confirmed",
                        }
                    )

            # 3. Fill valid dummy data (never real PII)
            for f in fields:
                loc = page.locator(f["selector"]).first
                if f["tag"] == "select":
                    continue
                if f["type"] == "checkbox":
                    loc.check()
                elif f["type"] == "email":
                    loc.fill("testuser@example.com")
                    checks["dummy_valid_input_tested"] = True
                elif f["type"] == "password":
                    # Only test presence without sending sensitive real credentials
                    loc.fill("DummyPass123!")
                    checks["dummy_valid_input_tested"] = True
                elif f["type"] in {"text", "textarea", "search", "tel", "url"}:
                    loc.fill("Test Value")
                    checks["dummy_valid_input_tested"] = True

            # Optionally trigger submit only if explicitly enabled on safe same-origin form
            if (
                allow_same_origin_submit
                and not is_external
                and safe_submit_label
                and form["has_submit_button"]
                and not form["submit_disabled"]
            ):
                # First test submitting empty required fields if present
                for f in fields:
                    if f["tag"] != "select" and f["type"] != "checkbox":
                        page.locator(f["selector"]).first.fill("")
                page.locator(f"{selector} button[type='submit'], {selector} input[type='submit'], {selector} button:not([type])").first.click(timeout=2000)
                page.wait_for_timeout(100)
                visible_errors = page.evaluate(
                    """(sel) => {
                        const form = document.querySelector(sel);
                        if (!form) return [];
                        return Array.from(form.querySelectorAll('[role="alert"], .error, .error-message, [aria-invalid="true"]'))
                            .map(e => (e.innerText || e.textContent || '').trim())
                            .filter(Boolean);
                    }""",
                    selector,
                )
                checks["visible_error_messages"] = visible_errors
                if required_fields and not visible_errors and not checks["client_validation_detected"]:
                    issues.append(
                        {
                            "issue": "Form did not display validation errors on empty required submission.",
                            "evidence_status": "confirmed",
                        }
                    )
        except PlaywrightError as exc:
            issues.append(
                {
                    "issue": f"Form testing encountered a browser error: {exc}",
                    "evidence_status": "unable_to_verify",
                }
            )

        results.append(
            {
                "form_selector": selector,
                "method": form["method"],
                "external_action": is_external,
                "field_count": len(fields),
                "fields": fields,
                "has_submit_button": form["has_submit_button"],
                "submit_disabled": form["submit_disabled"],
                "checks": checks,
                "issues": issues,
            }
        )

    return results
