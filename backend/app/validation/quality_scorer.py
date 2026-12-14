"""Analysis quality scoring module (measures analysis reliability, NOT website quality)."""

from typing import Any

from app.validation.base_validator import BaseValidator, ValidationContext

_EVIDENCE_SCORE_MAP: dict[str, float] = {
    "strong": 1.0,
    "good": 0.85,
    "partial": 0.55,
    "weak": 0.25,
    "missing": 0.0,
    "unchecked": 0.0,
}


class QualityScorer(BaseValidator):
    """Compute weighted 0-100 quality metrics over the validated multi-agent analysis."""

    name = "quality_scorer"

    def validate(self, context: ValidationContext) -> dict[str, Any]:
        findings = context.findings
        total = len(findings)
        weights = context.config.quality_weights
        weight_total = sum(weights.values())

        specialists = context.specialist_results or {}
        if isinstance(specialists, dict) and specialists:
            active_specialists = sum(
                1
                for val in specialists.values()
                if isinstance(val, dict) and val.get("status") == "success"
            )
            specialist_coverage = active_specialists / len(specialists)
        else:
            specialist_coverage = 1.0 if context.analysis_result.get("status") != "failed" else 0.0

        if total == 0:
            workflow_failed = context.analysis_result.get("status") == "failed"
            evidence_completeness = 0.0 if workflow_failed else 1.0
            confidence_quality = 0.0 if workflow_failed else 1.0
            finding_consistency = 1.0
            duplicate_rate = 0.0
            uniqueness = 1.0
            recommendation_relevance = (
                1.0
                if not context.recommendation_validation
                else sum(1 for r in context.recommendation_validation if r["status"] == "valid")
                / len(context.recommendation_validation)
            )
            validation_coverage = round(specialist_coverage, 4)
        else:
            evidence_completeness = (
                sum(_EVIDENCE_SCORE_MAP.get(f.evidence_quality, 0.0) for f in findings) / total
            )

            valid_conf_scores = [
                f.confidence for f in findings if f.confidence is not None and f.confidence_tier != "invalid"
            ]
            avg_conf = (sum(valid_conf_scores) / len(valid_conf_scores)) if valid_conf_scores else 0.0
            status_reliability = (
                sum(
                    1.0
                    if f.validation_status in {"validated", "duplicate"}
                    else (0.55 if f.validation_status in {"needs_review", "uncertain"} else 0.0)
                    for f in findings
                )
                / total
            )
            confidence_quality = 0.5 * avg_conf + 0.5 * status_reliability

            unresolved_contras = sum(
                1 for c in context.contradictions if c.get("requires_manual_review")
            )
            finding_consistency = max(0.0, 1.0 - (unresolved_contras / total))

            dup_count = sum(1 for f in findings if f.validation_status == "duplicate")
            duplicate_rate = dup_count / total
            uniqueness = 1.0 - duplicate_rate

            if context.recommendation_validation:
                valid_recs = sum(
                    1 for r in context.recommendation_validation if r["status"] == "valid"
                )
                recommendation_relevance = valid_recs / len(context.recommendation_validation)
            else:
                recommendation_relevance = 0.0

            non_rejected = sum(1 for f in findings if f.validation_status != "rejected")
            validation_coverage = (non_rejected / total) * (0.5 + 0.5 * specialist_coverage)

        components = {
            "evidence_completeness": round(evidence_completeness, 4),
            "confidence_quality": round(confidence_quality, 4),
            "finding_consistency": round(finding_consistency, 4),
            "uniqueness": round(uniqueness, 4),
            "recommendation_relevance": round(recommendation_relevance, 4),
            "validation_coverage": round(validation_coverage, 4),
        }

        weighted = sum(components[k] * weights[k] for k in weights) / weight_total
        overall_score = int(round(max(0.0, min(1.0, weighted)) * 100))

        context.overall_quality_score = overall_score
        context.quality_metrics = {
            "score_scope": "analysis_quality_not_website_quality",
            "overall_quality_score": overall_score,
            "evidence_completeness": components["evidence_completeness"],
            "confidence_quality": components["confidence_quality"],
            "finding_consistency": components["finding_consistency"],
            "duplicate_rate": round(duplicate_rate, 4),
            "uniqueness_score": components["uniqueness"],
            "recommendation_relevance": components["recommendation_relevance"],
            "validation_coverage": components["validation_coverage"],
            "specialist_agent_coverage": round(specialist_coverage, 4),
            "weights": dict(weights),
            "formula": (
                "100 * sum(metric_i * weight_i) / sum(weight_i), where uniqueness_score = 1 - duplicate_rate"
            ),
        }
        return context.quality_metrics
