"""Cross-agent and browser consistency validator distinguishing usability from functionality."""

import re
from typing import Any

from app.validation.base_validator import (
    BaseValidator,
    NormalizedFinding,
    ValidationContext,
)

_POSITIVE_EXISTENCE_CUES: tuple[str, ...] = ("is visible", "is present", "exists", "displayed clearly")
_NEGATIVE_EXISTENCE_CUES: tuple[str, ...] = ("is missing", "missing ", "not visible", "absent", "hidden")

_TARGET_SUBJECTS: tuple[str, ...] = (
    "button",
    "submit",
    "login",
    "nav",
    "navigation",
    "menu",
    "search",
    "header",
    "footer",
    "logo",
    "email",
    "password",
    "label",
    "form",
    "link",
)


def _extract_subject(text: str) -> str | None:
    lowered = text.lower()
    for subject in _TARGET_SUBJECTS:
        if re.search(rf"\b{re.escape(subject)}\b", lowered):
            return subject
    return None


def _is_usability_nav_concern(finding: NormalizedFinding) -> bool:
    combined = f"{finding.issue} {finding.category}".lower()
    nav_word = any(k in combined for k in ("navigation", "menu", "nav", "wayfinding", "link"))
    clarity_word = any(
        k in combined
        for k in ("unclear", "confusing", "ambiguous", "hard to find", "poorly organized", "unintuitive")
    )
    return nav_word and clarity_word


def _explicit_sufficient_contrast(text: str) -> bool:
    neg = re.search(
        r"\b(insufficient contrast|(?:not provide|lacks|without|no)\s+sufficient contrast)\b",
        text,
    )
    if neg:
        return False
    return bool(re.search(r"\bsufficient contrast\b", text))


def _explicit_insufficient_contrast(text: str) -> bool:
    return bool(
        re.search(
            r"\b(insufficient contrast|(?:not provide|lacks|without|no)\s+sufficient contrast)\b",
            text,
        )
    )


class ConsistencyValidator(BaseValidator):
    """Detect contradictions across agents and reconcile visual vs browser behavioral evidence."""

    name = "consistency_validator"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        active = [
            f
            for f in context.findings
            if f.validation_status not in {"rejected", "duplicate"}
        ]
        contradictions: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str]] = set()

        # 1. Cross-agent existence & opposing-state checks
        for idx, first in enumerate(active):
            t1 = f"{first.issue} {first.evidence}".lower()
            subj1 = _extract_subject(t1)
            if not subj1:
                continue

            f1_pos = any(cue in t1 for cue in _POSITIVE_EXISTENCE_CUES)
            f1_neg = any(cue in t1 for cue in _NEGATIVE_EXISTENCE_CUES)

            for second in active[idx + 1 :]:
                if first.source_agent == second.source_agent:
                    continue
                t2 = f"{second.issue} {second.evidence}".lower()
                subj2 = _extract_subject(t2)
                if subj1 != subj2:
                    continue

                f2_pos = any(cue in t2 for cue in _POSITIVE_EXISTENCE_CUES)
                f2_neg = any(cue in t2 for cue in _NEGATIVE_EXISTENCE_CUES)

                opposing_existence = (f1_pos and f2_neg) or (f1_neg and f2_pos)
                opposing_contrast = (
                    (_explicit_sufficient_contrast(t1) and _explicit_insufficient_contrast(t2))
                    or (_explicit_insufficient_contrast(t1) and _explicit_sufficient_contrast(t2))
                )

                if opposing_existence or opposing_contrast:
                    pair_key = tuple(sorted((first.finding_id, second.finding_id)))  # type: ignore[assignment]
                    if pair_key in seen_pairs:
                        continue
                    seen_pairs.add(pair_key)

                    first.contradiction_with.append(second.finding_id)
                    second.contradiction_with.append(first.finding_id)
                    first.escalate_status("needs_review")
                    second.escalate_status("needs_review")
                    msg = (
                        f"Contradictory statements between '{first.source_agent}' and "
                        f"'{second.source_agent}' regarding '{subj1}'."
                    )
                    first.add_reason(msg)
                    second.add_reason(msg)

                    contradictions.append(
                        {
                            "contradiction_id": f"CONTRA-{len(contradictions) + 1:03d}",
                            "contradiction_type": "opposing_agent_claims",
                            "finding_ids": [first.finding_id, second.finding_id],
                            "agents": [first.source_agent, second.source_agent],
                            "subject": subj1,
                            "functional_vs_usability": False,
                            "requires_manual_review": True,
                            "explanation": msg,
                        }
                    )

        # 2. Cross-check against Perception visible components
        perception_comps = (context.perception or {}).get("components") or []
        visible_labels = {
            f"{comp.get('label', '')} {comp.get('visible_text', '')} {comp.get('type', '')}".lower()
            for comp in perception_comps
            if isinstance(comp, dict)
        }
        for finding in active:
            t = finding.issue.lower()
            is_attribute_missing = any(
                attr in t for attr in ("missing label", "missing an explicit", "missing a label", "missing alt", "missing placeholder")
            )
            if not is_attribute_missing and (
                "is missing from" in t or "is missing on" in t or "button is missing" in t
            ):
                subj = _extract_subject(t)
                if subj and any(subj in label for label in visible_labels):
                    finding.contradiction_with.append("perception")
                    finding.escalate_status("needs_review")
                    msg = (
                        f"Finding '{finding.finding_id}' claims '{subj}' is missing, "
                        "but Perception detected matching visible element(s)."
                    )
                    finding.add_reason(msg)
                    contradictions.append(
                        {
                            "contradiction_id": f"CONTRA-{len(contradictions) + 1:03d}",
                            "contradiction_type": "agent_vs_perception",
                            "finding_ids": [finding.finding_id],
                            "agents": [finding.source_agent, "perception"],
                            "subject": subj,
                            "functional_vs_usability": False,
                            "requires_manual_review": True,
                            "explanation": msg,
                        }
                    )

        # 3. Functional correctness (Playwright) vs Usability quality reconciliation
        browser = context.browser_analysis
        if isinstance(browser, dict) and browser.get("status") == "success":
            nav_results = browser.get("navigation_results") or []
            internal_navs = [
                n for n in nav_results if isinstance(n, dict) and n.get("destination_type") == "internal"
            ]
            all_nav_ok = bool(internal_navs) and all(n.get("status") == "ok" for n in internal_navs)

            if all_nav_ok:
                for finding in active:
                    if _is_usability_nav_concern(finding):
                        msg = (
                            "Browser checks confirm internal navigation links resolve technically (HTTP 200), "
                            "which does not invalidate usability findings about unclear labels or navigation "
                            "structure (functional correctness is distinct from usability quality)."
                        )
                        finding.add_reason(msg)
                        contradictions.append(
                            {
                                "contradiction_id": f"CONTRA-{len(contradictions) + 1:03d}",
                                "contradiction_type": "functional_vs_usability",
                                "finding_ids": [finding.finding_id],
                                "agents": [finding.source_agent, "browser"],
                                "subject": "navigation",
                                "functional_vs_usability": True,
                                "requires_manual_review": False,
                                "explanation": msg,
                            }
                        )

            # Check factual functional contradiction: broken navigation detected in browser
            # vs finding claiming navigation works cleanly or vice versa.
            broken_navs = [
                n for n in nav_results if isinstance(n, dict) and n.get("status") in {"broken", "missing_destination"}
            ]
            if broken_navs:
                for finding in active:
                    t_lower = finding.issue.lower()
                    if "navigation works" in t_lower or "all links work" in t_lower:
                        finding.contradiction_with.append("browser")
                        finding.escalate_status("needs_review")
                        msg = (
                            f"Finding claims links work, contradicting browser check that detected "
                            f"{len(broken_navs)} broken or placeholder link(s)."
                        )
                        finding.add_reason(msg)
                        contradictions.append(
                            {
                                "contradiction_id": f"CONTRA-{len(contradictions) + 1:03d}",
                                "contradiction_type": "factual_browser_mismatch",
                                "finding_ids": [finding.finding_id],
                                "agents": [finding.source_agent, "browser"],
                                "subject": "navigation",
                                "functional_vs_usability": False,
                                "requires_manual_review": True,
                                "explanation": msg,
                            }
                        )

        context.contradictions = contradictions
        unresolved = sum(1 for c in contradictions if c.get("requires_manual_review"))
        return {
            "contradictions_count": len(contradictions),
            "unresolved_contradictions": unresolved,
        }
