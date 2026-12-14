"""Cross-agent duplicate finding detection and multi-source grouping."""

import re
from typing import Any

from app.validation.base_validator import (
    BaseValidator,
    NormalizedFinding,
    ValidationContext,
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "between",
        "by",
        "does",
        "for",
        "from",
        "has",
        "have",
        "in",
        "insufficient",
        "is",
        "it",
        "its",
        "lacks",
        "missing",
        "not",
        "of",
        "on",
        "or",
        "poor",
        "provide",
        "that",
        "the",
        "their",
        "this",
        "to",
        "unclear",
        "with",
        "weak",
    }
)

_CONCEPT_FAMILIES: dict[str, set[str]] = {
    "contrast": {"contrast", "legibility", "legible", "readable", "readability"},
    "alignment": {"alignment", "aligned", "misaligned", "misalignment", "grid"},
    "spacing": {"spacing", "padding", "margin", "crowded", "cramped", "whitespace"},
    "labels": {"label", "labels", "unlabeled", "placeholder", "aria"},
    "touch_target": {"target", "touch", "tap", "clickable", "small"},
    "navigation": {"navigation", "menu", "navbar", "nav", "breadcrumb"},
    "hierarchy": {"hierarchy", "heading", "prominence", "emphasis"},
    "feedback": {"feedback", "status", "loading", "indicator", "response"},
    "error_handling": {"error", "validation", "message", "warning", "alert"},
}

_ELEMENT_ANCHORS: frozenset[str] = frozenset(
    {
        "button",
        "submit",
        "login",
        "signup",
        "register",
        "email",
        "password",
        "username",
        "search",
        "header",
        "footer",
        "sidebar",
        "modal",
        "card",
        "table",
        "menu",
        "nav",
        "navigation",
        "link",
        "form",
        "input",
        "icon",
        "image",
        "text",
        "heading",
    }
)

_EVIDENCE_QUALITY_RANK: dict[str, int] = {
    "strong": 4,
    "good": 3,
    "partial": 2,
    "weak": 1,
    "missing": 0,
    "unchecked": 0,
}


def _tokenize(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def _canonical_concepts(tokens: set[str]) -> set[str]:
    concepts: set[str] = set()
    for concept, synonyms in _CONCEPT_FAMILIES.items():
        if tokens & synonyms:
            concepts.add(concept)
    return concepts


def _extract_anchors(tokens: set[str]) -> set[str]:
    return tokens & _ELEMENT_ANCHORS


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _has_opposing_polarity(first: NormalizedFinding, second: NormalizedFinding) -> bool:
    """Return True when two findings make opposing claims (e.g., visible vs missing)."""
    t1 = f"{first.issue} {first.evidence}".lower()
    t2 = f"{second.issue} {second.evidence}".lower()
    neg_re = re.compile(
        r"\b(is missing|not visible|insufficient contrast|(?:not provide|lacks|without|no)\s+sufficient contrast|broken|inaccessible)\b"
    )
    pos_re = re.compile(r"\b(is visible|is present|works properly|is accessible)\b")

    def _explicit_sufficient_contrast(text: str) -> bool:
        return bool(re.search(r"(?<!not\s)(?<!not provide\s)(?<!lacks\s)(?<!without\s)(?<!no\s)\bsufficient contrast\b", text)) and not bool(neg_re.search(text))

    p1_neg = bool(neg_re.search(t1))
    p2_neg = bool(neg_re.search(t2))
    p1_pos = (bool(pos_re.search(t1)) or _explicit_sufficient_contrast(t1)) and not p1_neg
    p2_pos = (bool(pos_re.search(t2)) or _explicit_sufficient_contrast(t2)) and not p2_neg
    return (p1_pos and p2_neg) or (p1_neg and p2_pos)


def _is_duplicate_pair(
    first: NormalizedFinding,
    second: NormalizedFinding,
    threshold: float,
) -> tuple[bool, float, str]:
    """Return (is_duplicate, similarity, reason) preserving distinct element issues."""
    if _has_opposing_polarity(first, second):
        return False, 0.0, ""

    t1 = _tokenize(f"{first.issue} {first.category}")
    t2 = _tokenize(f"{second.issue} {second.category}")
    sim = _jaccard(t1, t2)

    a1 = _extract_anchors(_tokenize(f"{first.issue} {first.evidence}"))
    a2 = _extract_anchors(_tokenize(f"{second.issue} {second.evidence}"))
    # If both reference concrete, completely disjoint UI elements, treat as distinct issues.
    if a1 and a2 and not (a1 & a2):
        return False, sim, ""

    c1 = _canonical_concepts(t1)
    c2 = _canonical_concepts(t2)
    shared_concepts = c1 & c2

    if first.source_agent == second.source_agent:
        if sim >= max(0.85, threshold):
            return True, round(sim, 3), "Near-identical finding repeated by the same agent."
        return False, sim, ""

    if shared_concepts and (sim >= threshold * 0.45 or bool(a1 & a2) or (not a1 and not a2)):
        return (
            True,
            round(max(sim, 0.70 if shared_concepts else sim), 3),
            f"Shared underlying issue concept ({', '.join(sorted(shared_concepts))}).",
        )

    if sim >= threshold:
        return True, round(sim, 3), f"High semantic token overlap (similarity={sim:.2f})."

    return False, sim, ""


def _rank_primary(finding: NormalizedFinding) -> tuple[int, float, int]:
    return (
        _EVIDENCE_QUALITY_RANK.get(finding.evidence_quality, 0),
        float(finding.confidence or 0.0),
        -len(finding.validation_reasons),
    )


class DuplicateValidator(BaseValidator):
    """Detect and group duplicate findings while preserving all original source agents."""

    name = "duplicate_validator"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        candidates = [f for f in context.findings if f.validation_status != "rejected"]
        threshold = context.config.duplicate_similarity_threshold

        visited: set[int] = set()
        groups: list[dict[str, Any]] = []
        dup_count = 0

        for idx, base in enumerate(candidates):
            if idx in visited:
                continue

            cluster = [base]
            reasons: list[str] = []
            max_sim = 0.0

            for jdx in range(idx + 1, len(candidates)):
                if jdx in visited:
                    continue
                other = candidates[jdx]
                is_dup, sim, reason = _is_duplicate_pair(base, other, threshold)
                if is_dup:
                    visited.add(jdx)
                    cluster.append(other)
                    reasons.append(reason)
                    max_sim = max(max_sim, sim)

            if len(cluster) > 1:
                visited.add(idx)
                primary = max(cluster, key=_rank_primary)
                combined_sources: list[str] = []
                for item in cluster:
                    if item.source_agent not in combined_sources:
                        combined_sources.append(item.source_agent)
                primary.source_agents = combined_sources

                secondary_ids: list[str] = []
                for item in cluster:
                    if item is primary:
                        continue
                    item.validation_status = "duplicate"
                    item.duplicate_of = primary.finding_id
                    item.add_reason(
                        f"Duplicate of '{primary.finding_id}' from '{primary.source_agent}'; "
                        "original finding preserved for traceability."
                    )
                    secondary_ids.append(item.finding_id)
                    dup_count += 1

                groups.append(
                    {
                        "group_id": f"DUP-{len(groups) + 1:03d}",
                        "primary_finding_id": primary.finding_id,
                        "duplicate_finding_ids": secondary_ids,
                        "source_agents": combined_sources,
                        "canonical_issue": primary.issue,
                        "similarity_score": round(max_sim, 3),
                        "reason": reasons[0] if reasons else "Shared underlying issue.",
                    }
                )

        context.duplicate_groups = groups
        return {
            "duplicate_groups_count": len(groups),
            "duplicate_findings_count": dup_count,
        }
