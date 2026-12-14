"""End-to-end Phase 10 validation pipeline coordinating all specialized validators."""

import json
import time
from typing import Any

from app.core.config import Settings
from app.core.exceptions import ValidationPipelineError
from app.validation.base_validator import (
    BaseValidator,
    NormalizedFinding,
    ValidationConfig,
    ValidationContext,
)
from app.validation.confidence_validator import ConfidenceValidator
from app.validation.consistency_validator import ConsistencyValidator
from app.validation.duplicate_validator import DuplicateValidator
from app.validation.evidence_validator import EvidenceValidator
from app.validation.quality_scorer import QualityScorer
from app.validation.recommendation_validator import RecommendationValidator
from app.validation.severity_validator import SeverityValidator

_AGENT_PREFIX: dict[str, str] = {
    "visual_design": "VD",
    "usability": "US",
    "accessibility": "A11Y",
    "ux_heuristics": "UX",
    "content_architecture": "CA",
}


def _coerce_analysis_payload(analysis_result: dict[str, Any] | str) -> dict[str, Any]:
    """Parse JSON string if passed and ensure analysis_result has valid dictionary structure."""
    if isinstance(analysis_result, str):
        try:
            parsed = json.loads(analysis_result)
        except json.JSONDecodeError as exc:
            raise ValidationPipelineError(
                f"Invalid JSON passed to validation pipeline: {exc.msg}"
            ) from exc
        if not isinstance(parsed, dict):
            raise ValidationPipelineError("Parsed analysis JSON must be an object.")
        return parsed

    if not isinstance(analysis_result, dict):
        raise ValidationPipelineError("Analysis result passed to validation pipeline must be a dictionary.")
    return analysis_result


def _extract_findings(specialist_results: dict[str, Any]) -> list[NormalizedFinding]:
    """Extract and normalize all findings across specialist agents while preserving originals."""
    extracted: list[NormalizedFinding] = []
    for agent_name, agent_payload in specialist_results.items():
        if agent_payload is None:
            continue
        if not isinstance(agent_payload, dict):
            raise ValidationPipelineError(
                f"Specialist result for '{agent_name}' must be a JSON object or null."
            )
        raw_findings = agent_payload.get("findings", [])
        if not isinstance(raw_findings, list):
            raise ValidationPipelineError(
                f"Field 'findings' for '{agent_name}' must be a list."
            )
        prefix = _AGENT_PREFIX.get(agent_name, agent_name[:4].upper())
        for idx, item in enumerate(raw_findings, start=1):
            if not isinstance(item, dict):
                raise ValidationPipelineError(
                    f"Finding #{idx} in '{agent_name}' must be a JSON object."
                )
            finding_id = str(item.get("finding_id") or f"{prefix}-{idx:03d}")
            raw_conf = item.get("confidence")
            conf: float | None = None
            if raw_conf is not None and not isinstance(raw_conf, bool):
                try:
                    conf = float(raw_conf)
                except (TypeError, ValueError):
                    conf = None

            extracted.append(
                NormalizedFinding(
                    finding_id=finding_id,
                    source_agent=agent_name,
                    issue=str(item.get("issue") or "").strip(),
                    category=str(item.get("category") or "general").strip(),
                    severity=str(item.get("severity") or "").strip().lower(),
                    evidence=str(item.get("evidence") or "").strip(),
                    recommendation=str(item.get("recommendation") or "").strip(),
                    confidence=conf,
                    uncertain=bool(item.get("uncertain", False)),
                    raw=dict(item),
                )
            )
    return extracted


class ValidationPipeline:
    """Orchestrates modular evidence, confidence, severity, duplicate, consistency, rec, and score checks."""

    def __init__(
        self,
        *,
        config: ValidationConfig | None = None,
        settings: Settings | None = None,
        validators: list[BaseValidator] | None = None,
    ) -> None:
        self.config = config or ValidationConfig.from_settings(settings)
        self.validators: list[BaseValidator] = validators or [
            EvidenceValidator(),
            ConfidenceValidator(),
            SeverityValidator(),
            DuplicateValidator(),
            ConsistencyValidator(),
            RecommendationValidator(),
            QualityScorer(),
        ]

    def run(self, analysis_result: dict[str, Any] | str) -> dict[str, Any]:
        """Run all validators sequentially and return standard Phase 10 validation JSON."""
        started = time.perf_counter()
        payload = _coerce_analysis_payload(analysis_result)

        specialist_results = payload.get("specialist_results")
        if specialist_results is None:
            specialist_results = {}
        if not isinstance(specialist_results, dict):
            raise ValidationPipelineError("Field 'specialist_results' must be a JSON object.")

        recommendations = payload.get("recommendations")
        if recommendations is not None and not isinstance(recommendations, dict):
            raise ValidationPipelineError("Field 'recommendations' must be a JSON object or null.")

        findings = _extract_findings(specialist_results)

        context = ValidationContext(
            analysis_result=payload,
            config=self.config,
            perception=payload.get("perception") if isinstance(payload.get("perception"), dict) else None,
            specialist_results=specialist_results,
            browser_analysis=(
                payload.get("browser_analysis")
                if isinstance(payload.get("browser_analysis"), dict)
                else None
            ),
            recommendations=recommendations,
            findings=findings,
        )

        stage_outputs: dict[str, Any] = {}
        for validator in self.validators:
            stage_outputs[validator.name] = validator.validate(context)

        total_findings = len(context.findings)
        validated_count = sum(1 for f in context.findings if f.validation_status == "validated")
        needs_review_count = sum(
            1 for f in context.findings if f.validation_status in {"needs_review", "uncertain"}
        )
        uncertain_count = sum(1 for f in context.findings if f.validation_status == "uncertain")
        rejected_count = sum(1 for f in context.findings if f.validation_status == "rejected")
        duplicate_count = sum(1 for f in context.findings if f.validation_status == "duplicate")

        conf_meta = stage_outputs.get("confidence_validator") or {}
        avg_confidence = float(conf_meta.get("average_confidence", 0.0))

        elapsed = round(time.perf_counter() - started, 4)

        if total_findings == 0:
            summary = "Validation completed on empty findings set; no specialist findings to audit."
        else:
            summary = (
                f"Validation completed for {total_findings} finding(s): "
                f"{validated_count} validated, {needs_review_count} need review/uncertain, "
                f"{duplicate_count} duplicate(s), {rejected_count} rejected "
                f"(analysis quality score: {context.overall_quality_score}/100)."
            )

        return {
            "validation_status": "completed",
            "overall_quality_score": context.overall_quality_score,
            "summary": summary,
            "metrics": {
                "total_findings": total_findings,
                "validated_findings": validated_count,
                "needs_review": needs_review_count,
                "uncertain_findings": uncertain_count,
                "rejected_findings": rejected_count,
                "duplicate_findings": duplicate_count,
                "average_confidence": avg_confidence,
            },
            "validated_findings": [f.to_dict() for f in context.findings],
            "duplicate_groups": context.duplicate_groups,
            "contradictions": context.contradictions,
            "recommendation_validation": context.recommendation_validation,
            "quality_metrics": context.quality_metrics,
            "execution_metadata": {
                "validators_executed": [v.name for v in self.validators],
                "execution_time": max(0.0, elapsed),
                "confidence_scores_are_estimated": True,
                "config": self.config.model_dump(),
            },
        }


def run_validation_pipeline(
    analysis_result: dict[str, Any] | str,
    *,
    config: ValidationConfig | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Convenience function executing ValidationPipeline over a LangGraph result payload."""
    return ValidationPipeline(config=config, settings=settings).run(analysis_result)
