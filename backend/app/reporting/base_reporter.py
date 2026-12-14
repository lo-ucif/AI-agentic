"""Base reporter contract, Pydantic report schema, normalization, and secret scrubbing."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.exceptions import ReportGenerationError, sanitize_error_message

DEFAULT_REPORT_VERSION = "1.0.0"

_SECRET_KEYS: frozenset[str] = frozenset(
    {"api_key", "llm_api_key", "authorization", "secret", "password", "token"}
)
_INLINE_SECRET_RE = re.compile(r"(gsk_[a-zA-Z0-9_-]{8,}|sk-[a-zA-Z0-9_-]{8,}|Bearer\s+[a-zA-Z0-9._-]+)")

AGENT_DISPLAY_NAMES: dict[str, str] = {
    "visual_design": "Visual Design Agent",
    "usability": "Usability Agent",
    "accessibility": "Accessibility Agent",
    "ux_heuristics": "UX Heuristics Agent",
    "content_architecture": "Content Architecture Agent",
    "recommendation": "Recommendation Agent",
    "perception": "Perception Agent",
}


def scrub_secrets(value: Any) -> Any:
    """Recursively remove or mask potential API keys/tokens before serializing reports."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in _SECRET_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = scrub_secrets(v)
        return cleaned
    if isinstance(value, list):
        return [scrub_secrets(item) for item in value]
    if isinstance(value, str):
        safe = sanitize_error_message(value)
        return _INLINE_SECRET_RE.sub("[REDACTED]", safe)
    return value


class ScreenshotReportInfo(BaseModel):
    """Metadata and asset reference for the evaluated screenshot."""

    available: bool = False
    image_id: str | None = None
    filename: str | None = None
    width: int | None = None
    height: int | None = None
    format: str | None = None
    channels: int | None = None
    asset_path: str | None = None


class ExecutiveSummaryReport(BaseModel):
    """High-level summary metrics computed solely from validated analysis outputs."""

    summary: str = "No summary available."
    quality_score: int | None = None
    quality_score_scope: str = "analysis_quality_not_website_quality"
    total_findings: int = 0
    validated_findings: int = 0
    needs_review: int = 0
    uncertain_findings: int = 0
    rejected_findings: int = 0
    duplicate_findings: int = 0
    average_confidence: float = 0.0
    severity_counts: dict[str, int] = Field(
        default_factory=lambda: {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    )


class ReportFindingItem(BaseModel):
    """Single normalized UI/UX finding entry inside a generated report."""

    finding_id: str
    issue: str
    description: str
    category: str = "general"
    severity: str = "medium"
    confidence: float | None = None
    evidence: str = ""
    evidence_source: str = "AI analysis"
    recommendation: str = ""
    source_agent: str
    source_agents: list[str] = Field(default_factory=list)
    validation_status: str = "unvalidated"
    validation_reasons: list[str] = Field(default_factory=list)


class UIUXAnalysisReport(BaseModel):
    """Versioned, schema-validated Phase 12 JSON/HTML report model."""

    report_version: str = DEFAULT_REPORT_VERSION
    generated_at: str
    project_name: str = "Usability Evaluator"
    analysis_id: str
    analysis_date: str
    mode: str = "screenshot_only"
    status: str = "completed"
    website_url: str | None = None
    screenshot: ScreenshotReportInfo = Field(default_factory=ScreenshotReportInfo)
    executive_summary: ExecutiveSummaryReport
    findings: list[ReportFindingItem] = Field(default_factory=list)
    agent_results: dict[str, Any] = Field(default_factory=dict)
    playwright_results: dict[str, Any] | None = None
    recommendations: dict[str, Any] | None = None
    validation_results: dict[str, Any] | None = None
    quality_score: int | None = None
    execution_metadata: dict[str, Any] = Field(default_factory=dict)


def normalize_analysis_to_report(
    source_data: dict[str, Any] | str,
    *,
    project_name: str = "Usability Evaluator",
    report_version: str = DEFAULT_REPORT_VERSION,
    screenshot_asset_path: str | None = None,
) -> UIUXAnalysisReport:
    """Convert an existing persisted analysis record or LangGraph result into a UIUXAnalysisReport."""
    if isinstance(source_data, str):
        try:
            source_data = json.loads(source_data)
        except json.JSONDecodeError as exc:
            raise ReportGenerationError(f"Invalid JSON input for report generation: {exc.msg}") from exc

    if not isinstance(source_data, dict):
        raise ReportGenerationError("Report source data must be a dictionary or valid JSON object.")

    scrubbed = scrub_secrets(source_data)
    # Support both full AnalysisRecord ({analysis_id, result: {...}, ...}) and raw LangGraph final_result
    is_record = "result" in scrubbed or "analysis_id" in scrubbed
    workflow_result: dict[str, Any]
    if isinstance(scrubbed.get("result"), dict):
        workflow_result = scrubbed["result"]
    elif not is_record:
        workflow_result = scrubbed
    else:
        workflow_result = scrubbed.get("result") or {}

    if not workflow_result and "specialist_results" not in scrubbed and "status" not in scrubbed:
        raise ReportGenerationError("Analysis data does not contain usable workflow or specialist results.")

    exec_meta = workflow_result.get("execution_metadata") or {}
    analysis_id = str(
        scrubbed.get("analysis_id") or exec_meta.get("workflow_id") or ""
    ).strip()
    if not analysis_id:
        raise ReportGenerationError("Missing required 'analysis_id' in report data.")

    analysis_date = str(
        scrubbed.get("completed_at")
        or scrubbed.get("created_at")
        or exec_meta.get("completed_at")
        or exec_meta.get("started_at")
        or datetime.now(timezone.utc).isoformat()
    )
    mode = str(scrubbed.get("mode") or exec_meta.get("mode") or "screenshot_only")
    status = str(scrubbed.get("status") or workflow_result.get("status") or "completed")
    website_url = scrubbed.get("website_url")
    if not website_url and isinstance(workflow_result.get("browser_analysis"), dict):
        page_info = workflow_result["browser_analysis"].get("page_info") or {}
        website_url = page_info.get("url")

    image_meta = scrubbed.get("image") or workflow_result.get("image_metadata") or {}
    has_screenshot = bool(image_meta.get("filename") or screenshot_asset_path)
    screenshot_info = ScreenshotReportInfo(
        available=has_screenshot,
        image_id=scrubbed.get("image_id") or image_meta.get("image_id"),
        filename=scrubbed.get("filename") or image_meta.get("filename"),
        width=image_meta.get("width"),
        height=image_meta.get("height"),
        format=image_meta.get("format"),
        channels=image_meta.get("channels"),
        asset_path=screenshot_asset_path,
    )

    specialist_results = workflow_result.get("specialist_results") or {}
    if not isinstance(specialist_results, dict):
        raise ReportGenerationError("Field 'specialist_results' must be a JSON object.")

    validation = workflow_result.get("validation")
    if validation is not None and not isinstance(validation, dict):
        raise ReportGenerationError("Field 'validation' must be a JSON object or null.")

    findings: list[ReportFindingItem] = []
    severity_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}

    validated_list = (
        validation.get("validated_findings")
        if isinstance(validation, dict) and isinstance(validation.get("validated_findings"), list)
        else []
    )

    if validated_list:
        for item in validated_list:
            if not isinstance(item, dict):
                continue
            sev = str(item.get("severity") or "medium").lower()
            v_status = str(item.get("validation_status") or "unvalidated")
            if v_status not in {"rejected", "duplicate"} and sev in severity_counts:
                severity_counts[sev] += 1
            src_agent = str(item.get("source_agent") or "unknown")
            findings.append(
                ReportFindingItem(
                    finding_id=str(item.get("finding_id") or f"F-{len(findings)+1:03d}"),
                    issue=str(item.get("issue") or "Unspecified issue"),
                    description=f"Category: {item.get('category', 'general')} — {item.get('issue', '')}",
                    category=str(item.get("category") or "general"),
                    severity=sev,
                    confidence=item.get("confidence"),
                    evidence=str(item.get("evidence") or ""),
                    evidence_source=str(item.get("evidence_source") or "AI analysis"),
                    recommendation=str(item.get("recommendation") or ""),
                    source_agent=src_agent,
                    source_agents=list(item.get("source_agents") or [src_agent]),
                    validation_status=v_status,
                    validation_reasons=list(item.get("validation_reasons") or []),
                )
            )
    else:
        for agent_name, payload in specialist_results.items():
            if not isinstance(payload, dict):
                continue
            for idx, item in enumerate(payload.get("findings") or [], start=1):
                if not isinstance(item, dict):
                    continue
                sev = str(item.get("severity") or "medium").lower()
                if sev in severity_counts:
                    severity_counts[sev] += 1
                findings.append(
                    ReportFindingItem(
                        finding_id=f"{agent_name[:3].upper()}-{idx:03d}",
                        issue=str(item.get("issue") or "Unspecified issue"),
                        description=f"Category: {item.get('category', 'general')} — {item.get('issue', '')}",
                        category=str(item.get("category") or "general"),
                        severity=sev,
                        confidence=item.get("confidence"),
                        evidence=str(item.get("evidence") or ""),
                        evidence_source="AI analysis",
                        recommendation=str(item.get("recommendation") or ""),
                        source_agent=agent_name,
                        source_agents=[agent_name],
                        validation_status="unvalidated",
                        validation_reasons=[],
                    )
                )

    val_metrics = (validation.get("metrics") or {}) if isinstance(validation, dict) else {}
    quality_score = (
        validation.get("overall_quality_score")
        if isinstance(validation, dict) and validation.get("validation_status") == "completed"
        else (scrubbed.get("summary_metrics") or {}).get("quality_score")
    )

    executive_summary = ExecutiveSummaryReport(
        summary=str(
            workflow_result.get("summary")
            or scrubbed.get("error")
            or "Analysis summary unavailable."
        ),
        quality_score=quality_score,
        total_findings=int(val_metrics.get("total_findings", len(findings))),
        validated_findings=int(val_metrics.get("validated_findings", 0)),
        needs_review=int(val_metrics.get("needs_review", 0)),
        uncertain_findings=int(val_metrics.get("uncertain_findings", 0)),
        rejected_findings=int(val_metrics.get("rejected_findings", 0)),
        duplicate_findings=int(val_metrics.get("duplicate_findings", 0)),
        average_confidence=float(val_metrics.get("average_confidence", 0.0)),
        severity_counts=severity_counts,
    )

    agent_results: dict[str, Any] = {}
    if workflow_result.get("perception") is not None:
        agent_results["perception"] = workflow_result["perception"]
    for name, val in specialist_results.items():
        agent_results[name] = val

    playwright_results = (
        workflow_result.get("browser_analysis")
        if isinstance(workflow_result.get("browser_analysis"), dict)
        else None
    )

    recommendations = (
        workflow_result.get("recommendations")
        if isinstance(workflow_result.get("recommendations"), dict)
        else None
    )

    return UIUXAnalysisReport(
        report_version=report_version,
        generated_at=datetime.now(timezone.utc).isoformat(),
        project_name=project_name,
        analysis_id=analysis_id,
        analysis_date=analysis_date,
        mode=mode,
        status=status,
        website_url=website_url,
        screenshot=screenshot_info,
        executive_summary=executive_summary,
        findings=findings,
        agent_results=agent_results,
        playwright_results=playwright_results,
        recommendations=recommendations,
        validation_results=validation,
        quality_score=quality_score,
        execution_metadata={
            **exec_meta,
            "errors": workflow_result.get("errors") or [],
        },
    )


class BaseReporter(ABC):
    """Abstract base class for JSON and HTML report generators."""

    format_name: str = "base"

    @abstractmethod
    def render(self, report: UIUXAnalysisReport, **kwargs: Any) -> str:
        """Render the validated report model into its target string representation."""
        raise NotImplementedError

    def save(self, report: UIUXAnalysisReport, output_path: Path, **kwargs: Any) -> Path:
        """Write rendered UTF-8 report to disk safely."""
        rendered = self.render(report, **kwargs)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        return output_path
