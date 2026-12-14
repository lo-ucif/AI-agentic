"""Schema-validated UTF-8 JSON report generator."""

import json
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import ReportGenerationError
from app.reporting.base_reporter import (
    DEFAULT_REPORT_VERSION,
    BaseReporter,
    UIUXAnalysisReport,
    normalize_analysis_to_report,
)


class JSONReporter(BaseReporter):
    """Generate and validate UTF-8 JSON usability reports."""

    format_name = "json"

    def build(
        self,
        source_data: dict[str, Any] | str | UIUXAnalysisReport,
        *,
        project_name: str = "Usability Evaluator",
        report_version: str = DEFAULT_REPORT_VERSION,
        screenshot_asset_path: str | None = None,
    ) -> UIUXAnalysisReport:
        """Build or re-validate a UIUXAnalysisReport instance."""
        if isinstance(source_data, UIUXAnalysisReport):
            try:
                return UIUXAnalysisReport.model_validate(source_data.model_dump())
            except ValidationError as exc:
                raise ReportGenerationError(f"JSON report schema validation failed: {exc}") from exc

        try:
            report = normalize_analysis_to_report(
                source_data,
                project_name=project_name,
                report_version=report_version,
                screenshot_asset_path=screenshot_asset_path,
            )
            return UIUXAnalysisReport.model_validate(report.model_dump())
        except ValidationError as exc:
            raise ReportGenerationError(f"JSON report schema validation failed: {exc}") from exc

    def render(self, report: UIUXAnalysisReport, **kwargs: Any) -> str:
        """Serialize UIUXAnalysisReport to formatted UTF-8 JSON preserving Unicode/Arabic."""
        validated = self.build(report)
        return json.dumps(validated.model_dump(), indent=2, ensure_ascii=False, default=str)
