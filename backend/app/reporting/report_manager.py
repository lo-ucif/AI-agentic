"""Report lifecycle manager handling unique storage, asset copying, and retrieval."""

from pathlib import Path
import re
import shutil
from typing import Any

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ImageNotFoundError,
    ImageValidationError,
    ReportGenerationError,
)
from app.reporting.base_reporter import (
    UIUXAnalysisReport,
    normalize_analysis_to_report,
)
from app.reporting.html_reporter import HTMLReporter
from app.reporting.json_reporter import JSONReporter
from app.services.analysis_service import get_analysis
from app.vision.image_validator import find_uploaded_image

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{3,64}$")
_SAFE_ASSET_RE = re.compile(r"^[a-zA-Z0-9._-]{1,128}$")


def _sanitize_id(analysis_id: str) -> str:
    cleaned = (analysis_id or "").strip()
    if not _SAFE_ID_RE.match(cleaned):
        raise ReportGenerationError("Invalid analysis ID format for report storage.")
    return cleaned


def _folder_name(analysis_id: str) -> str:
    safe = _sanitize_id(analysis_id)
    return safe if safe.startswith("analysis_") else f"analysis_{safe}"


class ReportManager:
    """Orchestrates JSON and HTML report generation and unique per-analysis folder persistence."""

    def __init__(self, *, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.json_reporter = JSONReporter()
        self.html_reporter = HTMLReporter()

    def _allocate_report_dir(self, analysis_id: str, *, allow_overwrite: bool) -> Path:
        base_dir = self.settings.get_reports_dir()
        base_name = _folder_name(analysis_id)
        candidate = (base_dir / base_name).resolve()
        if not candidate.is_relative_to(base_dir):
            raise ReportGenerationError("Unsafe report storage path.")

        if allow_overwrite or not (
            (candidate / "report.json").exists() or (candidate / "report.html").exists()
        ):
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate

        version = 2
        while True:
            next_dir = (base_dir / f"{base_name}_v{version}").resolve()
            if not next_dir.exists():
                next_dir.mkdir(parents=True, exist_ok=True)
                return next_dir
            version += 1

    def _copy_screenshot_asset(
        self,
        source_data: dict[str, Any],
        report_dir: Path,
    ) -> str | None:
        image_id = source_data.get("image_id") or (source_data.get("image") or {}).get("image_id")
        src_path: Path | None = None
        if isinstance(image_id, str) and image_id.strip():
            try:
                src_path, _ = find_uploaded_image(image_id.strip(), settings=self.settings)
            except (ImageNotFoundError, ImageValidationError):
                src_path = None

        if src_path is None:
            raw_path = source_data.get("screenshot_path")
            if isinstance(raw_path, str) and raw_path.strip():
                candidate = Path(raw_path.strip())
                if candidate.is_file():
                    src_path = candidate

        if src_path is None or not src_path.is_file():
            return None

        assets_dir = report_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        ext = src_path.suffix.lower() or ".png"
        dest_name = f"screenshot{ext}"
        shutil.copy2(src_path, assets_dir / dest_name)
        return f"assets/{dest_name}"

    def generate_reports(
        self,
        source_data: dict[str, Any] | str,
        *,
        allow_overwrite: bool = False,
    ) -> dict[str, Any]:
        """Generate and store both report.json and report.html from existing analysis data."""
        preliminary: UIUXAnalysisReport = self.json_reporter.build(
            source_data,
            project_name=self.settings.project_name,
            report_version=self.settings.report_version,
        )

        report_dir = self._allocate_report_dir(
            preliminary.analysis_id, allow_overwrite=allow_overwrite
        )
        asset_rel: str | None = None
        if isinstance(source_data, dict):
            asset_rel = self._copy_screenshot_asset(source_data, report_dir)

        final_report = self.json_reporter.build(
            source_data,
            project_name=self.settings.project_name,
            report_version=self.settings.report_version,
            screenshot_asset_path=asset_rel,
        )

        json_path = self.json_reporter.save(final_report, report_dir / "report.json")
        html_path = self.html_reporter.save(
            final_report, report_dir / "report.html", screenshot_src=asset_rel
        )

        return {
            "analysis_id": final_report.analysis_id,
            "report_version": final_report.report_version,
            "report_dir": str(report_dir),
            "json_path": str(json_path),
            "html_path": str(html_path),
            "asset_path": str(report_dir / asset_rel) if asset_rel else None,
            "report": final_report.model_dump(),
        }

    def get_or_generate_for_analysis(self, analysis_id: str) -> tuple[Path, Path, Path]:
        """Return existing report folder & files for analysis_id or generate cleanly from persisted record."""
        base_dir = self.settings.get_reports_dir()
        report_dir = (base_dir / _folder_name(analysis_id)).resolve()
        if not report_dir.is_relative_to(base_dir):
            raise ReportGenerationError("Unsafe report storage path.")

        json_path = report_dir / "report.json"
        html_path = report_dir / "report.html"
        if json_path.is_file() and html_path.is_file():
            return report_dir, json_path, html_path

        record = get_analysis(analysis_id, settings=self.settings)
        if record.get("status") in {"queued", "running", "cancelling"}:
            raise ReportGenerationError(
                "Analysis is still running; reports can be generated once finished.",
                status_code=409,
                error_code="analysis_not_ready",
            )
        self.generate_reports(record, allow_overwrite=True)
        return report_dir, json_path, html_path

    def get_json_report_path(self, analysis_id: str) -> Path:
        """Return path to stored/generated JSON report for analysis_id."""
        _, json_path, _ = self.get_or_generate_for_analysis(analysis_id)
        return json_path

    def get_html_report_path(self, analysis_id: str) -> Path:
        """Return path to stored/generated HTML report for analysis_id."""
        _, _, html_path = self.get_or_generate_for_analysis(analysis_id)
        return html_path

    def get_asset_path(self, analysis_id: str, filename: str) -> Path:
        """Safely resolve a copied screenshot asset file inside a generated report folder."""
        cleaned = (filename or "").strip()
        if not _SAFE_ASSET_RE.match(cleaned) or ".." in cleaned:
            raise ReportGenerationError("Invalid report asset filename.", status_code=400)
        report_dir, _, _ = self.get_or_generate_for_analysis(analysis_id)
        assets_dir = (report_dir / "assets").resolve()
        candidate = (assets_dir / cleaned).resolve()
        if not candidate.is_relative_to(assets_dir) or not candidate.is_file():
            raise ReportGenerationError("Report screenshot asset not found.", status_code=404)
        return candidate
