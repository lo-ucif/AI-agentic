"""Recommendation grounding, specificity, conflict, and priority validator."""

import re
from typing import Any

from app.validation.base_validator import (
    BaseValidator,
    NormalizedFinding,
    ValidationContext,
)

_PRIORITY_RANK: dict[str, int] = {
    "critical": 1,
    "high": 2,
    "medium": 3,
    "low": 4,
    "info": 5,
}

_GENERIC_PHRASES: tuple[str, ...] = (
    "improve ui",
    "improve ux",
    "improve design",
    "make it better",
    "fix usability",
    "enhance experience",
    "redesign page",
    "be more consistent",
)

_ACTION_VERBS: tuple[str, ...] = (
    "increase",
    "add",
    "align",
    "group",
    "label",
    "contrast",
    "resize",
    "separate",
    "display",
    "replace",
    "move",
    "reduce",
    "provide",
    "simplify",
    "clarify",
)

_ADD_EXPAND_VERBS: frozenset[str] = frozenset({"add", "keep", "expand", "show", "prominently"})
_REMOVE_HIDE_VERBS: frozenset[str] = frozenset({"remove", "delete", "hide", "eliminate"})

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "make",
        "use",
        "improve",
        "issue",
        "problem",
        "user",
        "users",
    }
)


def _tokens(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOPWORDS
    }


def _match_findings(
    rec_text: str,
    rec_category: str,
    surviving: list[NormalizedFinding],
) -> list[NormalizedFinding]:
    r_tokens = _tokens(f"{rec_text} {rec_category}")
    matches: list[tuple[int, NormalizedFinding]] = []
    for f in surviving:
        f_tokens = _tokens(f"{f.issue} {f.category} {f.recommendation}")
        overlap = len(r_tokens & f_tokens)
        cat_match = rec_category.lower() == f.category.lower() and bool(rec_category.strip())
        if overlap >= 2 or (cat_match and overlap >= 1):
            matches.append((overlap + (2 if cat_match else 0), f))
    matches.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in matches]


def _is_generic(text: str) -> bool:
    cleaned = text.strip().lower()
    if len(cleaned) < 16:
        return True
    if any(phrase == cleaned or (phrase in cleaned and len(cleaned) < 40) for phrase in _GENERIC_PHRASES):
        return True
    return not any(verb in cleaned for verb in _ACTION_VERBS)


class RecommendationValidator(BaseValidator):
    """Validate consolidated recommendations against surviving findings without inventing issues."""

    name = "recommendation_validator"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        surviving = [f for f in context.findings if f.validation_status != "rejected"]

        raw_recs: list[dict[str, Any]] = []
        rec_payload = context.recommendations
        if isinstance(rec_payload, dict) and isinstance(rec_payload.get("findings"), list):
            for idx, item in enumerate(rec_payload["findings"]):
                if isinstance(item, dict):
                    raw_recs.append(
                        {
                            "recommendation_id": f"REC-{idx + 1:03d}",
                            "text": str(item.get("recommendation") or item.get("issue") or "").strip(),
                            "issue": str(item.get("issue") or "").strip(),
                            "category": str(item.get("category") or "").strip(),
                            "severity": str(item.get("severity") or "medium").lower(),
                        }
                    )

        validated_recs: list[dict[str, Any]] = []
        valid_count = 0
        invalid_count = 0

        for rec in raw_recs:
            rec_text = rec["text"]
            combined_text = f"{rec['issue']} {rec_text}".strip()
            matched = _match_findings(combined_text, rec["category"], surviving)
            addressed_ids = [m.finding_id for m in matched]

            is_generic = _is_generic(rec_text)
            is_unrelated = len(surviving) > 0 and len(addressed_ids) == 0
            if not surviving and rec_text:
                is_unrelated = True

            highest_rank = min(
                (_PRIORITY_RANK.get(m.severity, 3) for m in matched),
                default=_PRIORITY_RANK.get(rec["severity"], 3),
            )

            reasons: list[str] = []
            status = "valid"
            if is_unrelated:
                status = "invalid_unrelated"
                reasons.append("Recommendation does not map to any surviving validated finding.")
            if is_generic:
                status = "needs_review" if status == "valid" else status
                reasons.append("Recommendation is too generic; lacks concrete actionable steps.")

            if status == "valid":
                valid_count += 1
            else:
                invalid_count += 1

            validated_recs.append(
                {
                    "recommendation_id": rec["recommendation_id"],
                    "recommendation": rec_text,
                    "category": rec["category"],
                    "severity": rec["severity"],
                    "impact_priority": f"P{highest_rank}",
                    "addressed_finding_ids": addressed_ids,
                    "is_generic": is_generic,
                    "is_unrelated": is_unrelated,
                    "contradicts_recommendation_ids": [],
                    "status": status,
                    "reasons": reasons,
                }
            )

        # Pairwise check for contradictory recommendations on the same target words
        for idx, first in enumerate(validated_recs):
            t1 = _tokens(first["recommendation"])
            for second in validated_recs[idx + 1 :]:
                t2 = _tokens(second["recommendation"])
                shared_nouns = (t1 & t2) - _ADD_EXPAND_VERBS - _REMOVE_HIDE_VERBS
                if not shared_nouns:
                    continue
                opp1 = bool(t1 & _ADD_EXPAND_VERBS) and bool(t2 & _REMOVE_HIDE_VERBS)
                opp2 = bool(t2 & _ADD_EXPAND_VERBS) and bool(t1 & _REMOVE_HIDE_VERBS)
                if opp1 or opp2:
                    first["contradicts_recommendation_ids"].append(second["recommendation_id"])
                    second["contradicts_recommendation_ids"].append(first["recommendation_id"])
                    for item in (first, second):
                        if item["status"] == "valid":
                            valid_count = max(0, valid_count - 1)
                            invalid_count += 1
                        item["status"] = "contradictory"
                        item["reasons"].append(
                            f"Opposing actions recommended on shared element(s): {', '.join(sorted(shared_nouns))}."
                        )

        validated_recs.sort(key=lambda r: int(r["impact_priority"][1:]))
        context.recommendation_validation = validated_recs
        return {
            "total_recommendations": len(validated_recs),
            "valid_recommendations": valid_count,
            "flagged_recommendations": invalid_count,
        }
