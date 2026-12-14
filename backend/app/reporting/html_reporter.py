"""Jinja2 HTML report generator rendering standalone offline-ready reports."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.reporting.base_reporter import (
    AGENT_DISPLAY_NAMES,
    DEFAULT_REPORT_VERSION,
    BaseReporter,
    UIUXAnalysisReport,
    normalize_analysis_to_report,
)

_TEMPLATES_DIR = Path(__file__).resolve().parent / "report_templates"
_SPECIALIST_ORDER: tuple[str, ...] = (
    "visual_design",
    "usability",
    "accessibility",
    "ux_heuristics",
    "content_architecture",
)


class HTMLReporter(BaseReporter):
    """Render UIUXAnalysisReport into a self-contained UTF-8 HTML document."""

    format_name = "html"

    def __init__(self, templates_dir: Path | None = None) -> None:
        tpl_dir = templates_dir or _TEMPLATES_DIR
        self._env = Environment(
            loader=FileSystemLoader(str(tpl_dir)),
            autoescape=select_autoescape(["html", "xml"]),
        )

    def render(
        self,
        report: UIUXAnalysisReport | dict[str, Any] | str,
        *,
        screenshot_src: str | None = None,
        project_name: str = "Usability Evaluator",
        report_version: str = DEFAULT_REPORT_VERSION,
        **_: Any,
    ) -> str:
        """Render validated report data through Jinja2 templates."""
        resolved = (
            report
            if isinstance(report, UIUXAnalysisReport)
            else normalize_analysis_to_report(
                report,
                project_name=project_name,
                report_version=report_version,
                screenshot_asset_path=screenshot_src,
            )
        )

        validated_buckets: dict[str, list[Any]] = {
            "validated": [],
            "uncertain_or_review": [],
            "rejected": [],
            "duplicate": [],
        }
        for f in resolved.findings:
            if f.validation_status == "validated":
                validated_buckets["validated"].append(f)
            elif f.validation_status in {"needs_review", "uncertain"}:
                validated_buckets["uncertain_or_review"].append(f)
            elif f.validation_status == "rejected":
                validated_buckets["rejected"].append(f)
            elif f.validation_status == "duplicate":
                validated_buckets["duplicate"].append(f)

        specialist_sections = [
            (key, AGENT_DISPLAY_NAMES.get(key, key), resolved.agent_results.get(key))
            for key in _SPECIALIST_ORDER
        ]

        template = self._env.get_template("report.html")
        return template.render(
            report=resolved,
            screenshot_src=screenshot_src or resolved.screenshot.asset_path,
            validated_buckets=validated_buckets,
            specialist_sections=specialist_sections,
        )
