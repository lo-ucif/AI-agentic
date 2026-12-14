"""Severity proportionality and impact alignment validator."""

from typing import Any

from app.validation.base_validator import (
    VALID_SEVERITIES,
    BaseValidator,
    ValidationContext,
)

_CRITICAL_HIGH_IMPACT_CUES: tuple[str, ...] = (
    "prevent",
    "unusable",
    "block",
    "cannot",
    "unable to",
    "inaccessible",
    "missing label",
    "contrast",
    "broken",
    "404",
    "error",
    "overlap",
    "obscure",
    "fail",
)

_COSMETIC_LOW_CUES: tuple[str, ...] = (
    "minor",
    "slight",
    "slightly",
    "cosmetic",
    "trivial",
    "tiny",
    "polish",
    "nicer",
)


class SeverityValidator(BaseValidator):
    """Validate severity levels against impact indicators and evidential support."""

    name = "severity_validator"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        adjusted_count = 0
        invalid_count = 0

        for finding in context.findings:
            sev = (finding.severity or "").strip().lower()
            if sev not in VALID_SEVERITIES:
                finding.severity_assessment = "invalid_severity"
                finding.recommended_severity = "medium"
                finding.escalate_status("needs_review")
                finding.add_reason(
                    f"Unsupported severity '{finding.severity}'; expected one of {VALID_SEVERITIES}."
                )
                invalid_count += 1
                continue

            finding.severity = sev
            combined = f"{finding.issue} {finding.evidence}".lower()
            is_high_impact = any(cue in combined for cue in _CRITICAL_HIGH_IMPACT_CUES)
            is_cosmetic = any(cue in combined for cue in _COSMETIC_LOW_CUES)

            if sev in {"critical", "high"}:
                if finding.evidence_quality in {"missing", "weak"} or finding.uncertain or (
                    finding.confidence is not None
                    and finding.confidence < context.config.moderate_confidence_threshold
                ):
                    finding.severity_assessment = "overstated_without_evidence"
                    finding.recommended_severity = "medium"
                    if finding.validation_status not in {"rejected", "duplicate"}:
                        finding.escalate_status("needs_review")
                    finding.add_reason(
                        f"Severity '{sev}' is overstated relative to {finding.evidence_quality} "
                        "evidence or uncertainty; recommend downgrading to 'medium' pending verification."
                    )
                    adjusted_count += 1
                elif sev == "critical" and is_cosmetic and not is_high_impact:
                    finding.severity_assessment = "overstated_impact"
                    finding.recommended_severity = "low"
                    if finding.validation_status not in {"rejected", "duplicate"}:
                        finding.escalate_status("needs_review")
                    finding.add_reason(
                        "Severity 'critical' conflicts with minor/cosmetic impact wording."
                    )
                    adjusted_count += 1
                elif sev == "critical" and not is_high_impact:
                    finding.severity_assessment = "requires_impact_confirmation"
                    finding.recommended_severity = "high"
                    if finding.validation_status not in {"rejected", "duplicate"}:
                        finding.escalate_status("needs_review")
                    finding.add_reason(
                        "Critical severity assigned without explicit task-blocking or accessibility-barrier indicator."
                    )
                    adjusted_count += 1
                else:
                    finding.severity_assessment = "reasonable"
            else:
                finding.severity_assessment = "reasonable"

        return {
            "severity_adjusted_recommendations": adjusted_count,
            "invalid_severities": invalid_count,
        }
