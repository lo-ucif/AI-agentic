"""Evidence completeness, grounding, and behavioral-vs-visual support validator."""

import re
from typing import Any

from app.validation.base_validator import (
    BaseValidator,
    EvidenceSourceType,
    NormalizedFinding,
    ValidationContext,
)

_EMPTY_EVIDENCE_MARKERS: frozenset[str] = frozenset(
    {
        "n/a",
        "na",
        "none",
        "null",
        "unknown",
        "not provided",
        "no evidence",
        "unavailable",
        "tbd",
        "-",
    }
)

_BEHAVIORAL_PATTERNS: tuple[str, ...] = (
    "keyboard trap",
    "keyboard navigation",
    "tab order",
    "screen reader",
    "focus does not",
    "does not respond",
    "unresponsive",
    "clicking",
    "click fails",
    "submit fails",
    "form submission",
    "redirects to",
    "404",
    "broken link",
    "console error",
    "uncaught exception",
    "network error",
    "hover state",
    "dynamic validation",
)

_BROWSER_EVIDENCE_MARKERS: tuple[str, ...] = (
    "playwright",
    "browser",
    "console",
    "network",
    "http 4",
    "http 5",
    "404",
    "request_failed",
    "navigation_results",
    "form_results",
    "interactions",
    "dom inspection",
)

_OCR_EVIDENCE_MARKERS: tuple[str, ...] = (
    "ocr",
    "tesseract",
    "extracted text",
    "bounding box",
    "bbox",
)

_SCREENSHOT_ANCHOR_MARKERS: tuple[str, ...] = (
    "screenshot",
    "visible",
    "image",
    "spacing",
    "contrast",
    "color",
    "font",
    "header",
    "footer",
    "button",
    "input",
    "label",
    "icon",
    "menu",
    "x=",
    "y=",
    "px",
    "top",
    "left",
    "bottom",
    "right",
)


def _extract_reference_tokens(context: ValidationContext) -> set[str]:
    """Collect visible text and element labels observed in Perception and OCR."""
    tokens: set[str] = set()
    perception = context.perception or {}
    for comp in perception.get("components") or []:
        if isinstance(comp, dict):
            for key in ("label", "visible_text", "type"):
                val = comp.get(key)
                if isinstance(val, str) and len(val.strip()) >= 3:
                    tokens.add(val.strip().lower())

    ocr = (context.analysis_result.get("ocr") or context.analysis_result.get("ocr_text") or {})
    if isinstance(ocr, dict):
        full_text = ocr.get("full_text")
        if isinstance(full_text, str):
            for word in re.findall(r"[a-zA-Z0-9_-]{3,}", full_text.lower()):
                tokens.add(word)
    return tokens


def _browser_supports_claim(finding: NormalizedFinding, browser_analysis: dict[str, Any] | None) -> bool:
    """Return True if Playwright browser_analysis contains corroborating evidence."""
    if not isinstance(browser_analysis, dict) or browser_analysis.get("status") != "success":
        return False

    combined = f"{finding.issue} {finding.evidence}".lower()
    if any(err for err in browser_analysis.get("console_errors") or []) and "console" in combined:
        return True
    if any(err for err in browser_analysis.get("network_errors") or []) and any(
        k in combined for k in ("network", "404", "http", "broken")
    ):
        return True
    for nav in browser_analysis.get("navigation_results") or []:
        if isinstance(nav, dict) and nav.get("status") in {"broken", "missing_destination"}:
            if any(k in combined for k in ("link", "navigation", "404", "href", "broken")):
                return True
    for form in browser_analysis.get("form_results") or []:
        if isinstance(form, dict) and form.get("issues"):
            if any(k in combined for k in ("form", "label", "validation", "input", "required")):
                return True
    for inter in browser_analysis.get("interactions") or []:
        if isinstance(inter, dict) and inter.get("status") in {"no_observable_change", "error", "disabled"}:
            if any(k in combined for k in ("button", "click", "respond", "disabled", "interaction")):
                return True
    return False


def _classify_evidence_source(
    finding: NormalizedFinding,
    context: ValidationContext,
) -> EvidenceSourceType:
    ev_lower = finding.evidence.lower()
    if context.browser_analysis and any(m in ev_lower for m in _BROWSER_EVIDENCE_MARKERS):
        return "browser"
    if any(m in ev_lower for m in _OCR_EVIDENCE_MARKERS):
        return "OCR"
    if finding.source_agent == "accessibility" and any(
        k in ev_lower for k in ("wcag", "contrast", "aria", "alt", "focus", "readability")
    ):
        return "accessibility inspection"
    if any(m in ev_lower for m in _SCREENSHOT_ANCHOR_MARKERS):
        return "screenshot"
    return "AI analysis"


class EvidenceValidator(BaseValidator):
    """Verify every finding is backed by relevant visual, OCR, or browser evidence."""

    name = "evidence_validator"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        ref_tokens = _extract_reference_tokens(context)
        browser_available = (
            isinstance(context.browser_analysis, dict)
            and context.browser_analysis.get("status") == "success"
        )

        counts = {"strong": 0, "good": 0, "partial": 0, "weak": 0, "missing": 0}

        for finding in context.findings:
            ev_clean = (finding.evidence or "").strip()
            ev_lower = ev_clean.lower()

            if len(ev_clean) < 8 or ev_lower in _EMPTY_EVIDENCE_MARKERS:
                finding.evidence_source = "AI analysis"
                finding.evidence_quality = "missing"
                finding.verification_status = "unsupported"
                finding.escalate_status("rejected")
                finding.add_reason("Missing or non-substantive supporting evidence.")
                counts["missing"] += 1
                continue

            finding.evidence_source = _classify_evidence_source(finding, context)
            combined_lower = f"{finding.issue} {ev_clean}".lower()

            requires_browser = any(pat in combined_lower for pat in _BEHAVIORAL_PATTERNS)
            has_browser_support = _browser_supports_claim(finding, context.browser_analysis)

            if requires_browser and not has_browser_support:
                finding.evidence_quality = "partial"
                finding.verification_status = "potential_issue"
                finding.escalate_status("uncertain" if finding.uncertain else "needs_review")
                msg = (
                    "Behavioral or runtime claim requires confirming Playwright browser interaction "
                    "evidence; screenshot alone cannot prove runtime behavior."
                )
                if browser_available:
                    msg = (
                        "Behavioral claim was not corroborated by available Playwright browser results; "
                        "marked for review."
                    )
                finding.add_reason(msg)
                counts["partial"] += 1
                continue

            has_anchor = any(m in ev_lower for m in (*_SCREENSHOT_ANCHOR_MARKERS, *_OCR_EVIDENCE_MARKERS))
            token_overlap = any(tok in combined_lower for tok in ref_tokens)
            has_coordinates = bool(re.search(r"\b\d+\s*(px|%|x\d+)?\b", ev_lower))

            if has_browser_support or (has_anchor and (token_overlap or has_coordinates)):
                finding.evidence_quality = "strong"
                finding.verification_status = "potential_issue" if finding.uncertain else "confirmed"
                counts["strong"] += 1
            elif has_anchor or token_overlap:
                finding.evidence_quality = "good"
                finding.verification_status = "potential_issue" if finding.uncertain else "confirmed"
                counts["good"] += 1
            else:
                finding.evidence_quality = "weak"
                finding.verification_status = "potential_issue"
                finding.escalate_status("needs_review")
                finding.add_reason(
                    "Evidence relies on general AI observation without clear screenshot, OCR, or browser anchors."
                )
                counts["weak"] += 1

        return {"evidence_quality_counts": counts}
