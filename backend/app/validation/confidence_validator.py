"""Confidence tier assessment and uncertainty detection validator."""

import math
from typing import Any

from app.validation.base_validator import BaseValidator, ValidationContext


class ConfidenceValidator(BaseValidator):
    """Evaluate estimated AI confidence scores against configurable thresholds."""

    name = "confidence_validator"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        cfg = context.config
        tier_counts = {"high": 0, "good": 0, "moderate": 0, "low": 0, "invalid": 0}
        valid_scores: list[float] = []

        for finding in context.findings:
            score = finding.confidence
            if (
                score is None
                or isinstance(score, bool)
                or not isinstance(score, (int, float))
                or math.isnan(float(score))
                or not (0.0 <= float(score) <= 1.0)
            ):
                finding.confidence_tier = "invalid"
                finding.escalate_status("rejected")
                finding.add_reason(
                    "Invalid or out-of-range estimated confidence score (must be in [0.0, 1.0])."
                )
                tier_counts["invalid"] += 1
                continue

            val = float(score)
            finding.confidence = val
            valid_scores.append(val)

            if val >= cfg.high_confidence_threshold:
                finding.confidence_tier = "high"
                tier_counts["high"] += 1
            elif val >= cfg.good_confidence_threshold:
                finding.confidence_tier = "good"
                tier_counts["good"] += 1
            elif val >= cfg.moderate_confidence_threshold:
                finding.confidence_tier = "moderate"
                tier_counts["moderate"] += 1
                if finding.uncertain:
                    finding.escalate_status("uncertain")
                    finding.add_reason(
                        "Finding is marked uncertain with moderate estimated confidence."
                    )
            else:
                finding.confidence_tier = "low"
                tier_counts["low"] += 1
                finding.escalate_status("uncertain")
                finding.add_reason(
                    f"Low estimated confidence ({val:.2f} < {cfg.moderate_confidence_threshold:.2f}); "
                    "requires verification rather than treating as confirmed."
                )

            if finding.uncertain and finding.validation_status == "validated":
                finding.escalate_status("uncertain")
                finding.add_reason("Agent flagged finding as uncertain; requires confirmation.")

            if (
                finding.confidence_tier == "high"
                and finding.evidence_quality in {"weak", "partial"}
                and finding.validation_status not in {"rejected", "duplicate"}
            ):
                finding.escalate_status("needs_review")
                finding.add_reason(
                    "High estimated confidence is unsupported by weak/partial evidence; "
                    "AI confidence is non-calibrated."
                )

        avg_confidence = (
            round(sum(valid_scores) / len(valid_scores), 4) if valid_scores else 0.0
        )
        return {
            "confidence_tiers": tier_counts,
            "average_confidence": avg_confidence,
        }
