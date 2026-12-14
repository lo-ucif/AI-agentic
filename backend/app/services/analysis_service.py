"""Persistent analysis run manager executing LangGraph workflows with live progress tracking."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any
from uuid import uuid4

from app.browser.browser_manager import validate_url
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AnalysisNotFoundError,
    sanitize_error_message,
)
from app.orchestration import analyze_screenshot
from app.vision.image_validator import find_uploaded_image, save_validated_upload

logger = logging.getLogger(__name__)

_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")

WORKFLOW_STEP_ORDER: tuple[str, ...] = (
    "image_processing",
    "perception",
    "visual_design",
    "usability",
    "accessibility",
    "ux_heuristics",
    "content_architecture",
    "browser",
    "recommendation",
    "validation",
)

_STORE_LOCK = threading.RLock()
_CANCEL_EVENTS: dict[str, threading.Event] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_analysis_id(analysis_id: str) -> str:
    cleaned = (analysis_id or "").strip()
    if not _SAFE_ID_RE.match(cleaned):
        raise AnalysisNotFoundError("Invalid analysis ID format.")
    return cleaned


def _record_path(analysis_id: str, settings: Settings) -> Path:
    safe_id = _validate_analysis_id(analysis_id)
    base_dir = settings.get_analyses_dir()
    candidate = (base_dir / f"{safe_id}.json").resolve()
    if not candidate.is_relative_to(base_dir):
        raise AnalysisNotFoundError("Invalid analysis storage path.")
    return candidate


def _write_record(record: dict[str, Any], settings: Settings) -> None:
    path = _record_path(record["analysis_id"], settings)
    payload = json.dumps(record, indent=2, default=str)
    with _STORE_LOCK:
        tmp_path = path.with_name(f"{path.stem}.{uuid4().hex[:8]}.tmp")
        try:
            tmp_path.write_text(payload, encoding="utf-8")
            for attempt in range(5):
                try:
                    tmp_path.replace(path)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.01 * (attempt + 1))
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass


def _read_record(analysis_id: str, settings: Settings) -> dict[str, Any]:
    path = _record_path(analysis_id, settings)
    with _STORE_LOCK:
        if not path.is_file():
            raise AnalysisNotFoundError(f"Analysis '{analysis_id}' was not found.")
        return json.loads(path.read_text(encoding="utf-8"))


def _compute_progress(steps: dict[str, str]) -> tuple[int, int, int]:
    total = len(WORKFLOW_STEP_ORDER)
    terminal = {"success", "failed", "skipped", "cancelled"}
    completed = sum(1 for step in WORKFLOW_STEP_ORDER if steps.get(step) in terminal)
    percent = int(round((completed / total) * 100)) if total else 0
    return completed, total, percent


def _compute_summary_metrics(result: dict[str, Any] | None) -> dict[str, Any]:
    severity_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    if not isinstance(result, dict):
        return {
            "quality_score": None,
            "total_findings": 0,
            "validated_findings": 0,
            "needs_review": 0,
            "rejected_findings": 0,
            "duplicate_findings": 0,
            "average_confidence": 0.0,
            "severity_counts": severity_counts,
        }

    validation = result.get("validation")
    if isinstance(validation, dict) and validation.get("validation_status") == "completed":
        metrics = validation.get("metrics") or {}
        for item in validation.get("validated_findings") or []:
            if not isinstance(item, dict):
                continue
            if item.get("validation_status") in {"rejected", "duplicate"}:
                continue
            sev = str(item.get("severity") or "medium").lower()
            if sev in severity_counts:
                severity_counts[sev] += 1

        return {
            "quality_score": validation.get("overall_quality_score"),
            "total_findings": int(metrics.get("total_findings", 0)),
            "validated_findings": int(metrics.get("validated_findings", 0)),
            "needs_review": int(metrics.get("needs_review", 0)),
            "rejected_findings": int(metrics.get("rejected_findings", 0)),
            "duplicate_findings": int(metrics.get("duplicate_findings", 0)),
            "average_confidence": float(metrics.get("average_confidence", 0.0)),
            "severity_counts": severity_counts,
        }

    # Fallback if validation failed or was skipped
    total = 0
    specialists = result.get("specialist_results") or {}
    if isinstance(specialists, dict):
        for payload in specialists.values():
            if not isinstance(payload, dict):
                continue
            for item in payload.get("findings") or []:
                if not isinstance(item, dict):
                    continue
                total += 1
                sev = str(item.get("severity") or "medium").lower()
                if sev in severity_counts:
                    severity_counts[sev] += 1

    return {
        "quality_score": None,
        "total_findings": total,
        "validated_findings": 0,
        "needs_review": 0,
        "rejected_findings": 0,
        "duplicate_findings": 0,
        "average_confidence": 0.0,
        "severity_counts": severity_counts,
    }


def _to_summary_item(record: dict[str, Any]) -> dict[str, Any]:
    metrics = record.get("summary_metrics") or {}
    return {
        "analysis_id": record["analysis_id"],
        "image_id": record["image_id"],
        "filename": record["filename"],
        "preview_url": record["preview_url"],
        "website_url": record.get("website_url"),
        "mode": record.get("mode", "screenshot_only"),
        "status": record["status"],
        "created_at": record["created_at"],
        "updated_at": record["updated_at"],
        "completed_at": record.get("completed_at"),
        "quality_score": metrics.get("quality_score"),
        "total_findings": metrics.get("total_findings", 0),
        "severity_counts": metrics.get(
            "severity_counts", {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
        ),
        "error": record.get("error"),
    }


def _execute_analysis_job(
    analysis_id: str,
    screenshot_path: Path,
    *,
    image_id: str,
    website_url: str | None,
    settings: Settings,
    agents: dict[str, Any] | None,
    cancel_event: threading.Event,
) -> None:
    secret = settings.get_llm_api_key()

    def _on_progress(step: str, step_status: str) -> None:
        with _STORE_LOCK:
            try:
                current = _read_record(analysis_id, settings)
            except AnalysisNotFoundError:
                return
            if current["status"] in {"cancelled", "cancelling"}:
                return
            steps = dict(current.get("steps") or {})
            steps[step] = step_status
            current["steps"] = steps
            current["updated_at"] = _now_iso()
            if current["status"] == "queued":
                current["status"] = "running"
            _write_record(current, settings)

    try:
        with _STORE_LOCK:
            rec = _read_record(analysis_id, settings)
            rec["status"] = "running"
            rec["updated_at"] = _now_iso()
            _write_record(rec, settings)

        result = analyze_screenshot(
            screenshot_path,
            website_url=website_url,
            image_id=image_id,
            agents=agents,
            settings=settings,
            progress_callback=_on_progress,
            cancel_event=cancel_event,
        )

        with _STORE_LOCK:
            rec = _read_record(analysis_id, settings)
            steps = dict(rec.get("steps") or {})
            agent_statuses = ((result.get("execution_metadata") or {}).get("agents") or {})
            for step_name, val in agent_statuses.items():
                steps[step_name] = val
            if not website_url:
                steps["browser"] = "skipped"
            if steps.get("image_processing") == "pending" and result.get("status") != "failed":
                steps["image_processing"] = "success"

            rec["steps"] = steps
            rec["result"] = result
            rec["summary_metrics"] = _compute_summary_metrics(result)
            rec["completed_at"] = _now_iso()
            rec["updated_at"] = rec["completed_at"]

            if cancel_event.is_set() or rec["status"] == "cancelling":
                rec["status"] = "cancelled"
                rec["error"] = "Analysis was cancelled by user."
            else:
                wf_status = result.get("status", "failed")
                rec["status"] = "completed" if wf_status in {"success", "partial_success"} else "failed"
                if wf_status == "failed":
                    errs = result.get("errors") or []
                    rec["error"] = (
                        errs[0].get("message") if errs and isinstance(errs[0], dict) else result.get("summary")
                    )

            _write_record(rec, settings)
    except Exception as exc:
        logger.exception("Analysis background execution failed: analysis_id=%s", analysis_id)
        try:
            rec = _read_record(analysis_id, settings)
            safe_msg = sanitize_error_message(str(exc) or type(exc).__name__, secret=secret)
            rec["status"] = "cancelled" if cancel_event.is_set() else "failed"
            rec["error"] = safe_msg
            rec["completed_at"] = _now_iso()
            rec["updated_at"] = rec["completed_at"]
            _write_record(rec, settings)
        except Exception:
            pass
    finally:
        _CANCEL_EVENTS.pop(analysis_id, None)


def start_analysis(
    file_bytes: bytes,
    filename: str | None,
    *,
    website_url: str | None = None,
    settings: Settings | None = None,
    agents: dict[str, Any] | None = None,
    run_in_background: bool = True,
) -> dict[str, Any]:
    """Validate screenshot/URL inputs, persist initial run state, and start LangGraph execution."""
    cfg = settings or get_settings()
    cleaned_url: str | None = None
    if website_url and website_url.strip():
        cleaned_url = validate_url(website_url)

    stored = save_validated_upload(file_bytes, filename, settings=cfg)
    screenshot_path, _ = find_uploaded_image(stored.image_id, settings=cfg)

    analysis_id = uuid4().hex[:16]
    now = _now_iso()
    steps = {step: "pending" for step in WORKFLOW_STEP_ORDER}
    if not cleaned_url:
        steps["browser"] = "skipped"

    record: dict[str, Any] = {
        "analysis_id": analysis_id,
        "image_id": stored.image_id,
        "filename": stored.original_filename,
        "preview_url": f"/api/v1/images/{stored.image_id}/preview",
        "image": {
            "image_id": stored.image_id,
            "filename": stored.original_filename,
            "width": stored.width,
            "height": stored.height,
            "format": stored.format,
            "channels": stored.channels,
        },
        "website_url": cleaned_url,
        "mode": "screenshot_and_url" if cleaned_url else "screenshot_only",
        "status": "queued",
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
        "steps": steps,
        "summary_metrics": _compute_summary_metrics(None),
        "result": None,
        "error": None,
    }
    _write_record(record, cfg)

    cancel_event = threading.Event()
    _CANCEL_EVENTS[analysis_id] = cancel_event

    if run_in_background:
        worker = threading.Thread(
            target=_execute_analysis_job,
            args=(analysis_id, screenshot_path),
            kwargs={
                "image_id": stored.image_id,
                "website_url": cleaned_url,
                "settings": cfg,
                "agents": agents,
                "cancel_event": cancel_event,
            },
            daemon=True,
        )
        worker.start()
    else:
        _execute_analysis_job(
            analysis_id,
            screenshot_path,
            image_id=stored.image_id,
            website_url=cleaned_url,
            settings=cfg,
            agents=agents,
            cancel_event=cancel_event,
        )
        record = _read_record(analysis_id, cfg)

    return record


def get_analysis(analysis_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Return full analysis record including validated results."""
    cfg = settings or get_settings()
    return _read_record(analysis_id, cfg)


def get_analysis_status(analysis_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Return lightweight live execution status and step states for polling."""
    cfg = settings or get_settings()
    record = _read_record(analysis_id, cfg)
    steps = record.get("steps") or {}
    completed_steps, total_steps, progress_percent = _compute_progress(steps)
    return {
        "analysis_id": record["analysis_id"],
        "status": record["status"],
        "mode": record.get("mode", "screenshot_only"),
        "website_url": record.get("website_url"),
        "steps": steps,
        "completed_steps": completed_steps,
        "total_steps": total_steps,
        "progress_percent": progress_percent,
        "updated_at": record["updated_at"],
        "completed_at": record.get("completed_at"),
        "error": record.get("error"),
        "can_cancel": record["status"] in {"queued", "running"},
    }


def list_analyses(*, settings: Settings | None = None) -> dict[str, Any]:
    """List all persisted analyses newest-first with aggregate dashboard metrics."""
    cfg = settings or get_settings()
    base_dir = cfg.get_analyses_dir()
    items: list[dict[str, Any]] = []

    with _STORE_LOCK:
        files = list(base_dir.glob("*.json"))
        for path in files:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "analysis_id" in raw:
                    items.append(raw)
            except Exception:
                continue

    items.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    summaries = [_to_summary_item(r) for r in items]

    total = len(summaries)
    completed = sum(1 for s in summaries if s["status"] == "completed")
    failed = sum(1 for s in summaries if s["status"] == "failed")
    cancelled = sum(1 for s in summaries if s["status"] == "cancelled")
    running = sum(1 for s in summaries if s["status"] in {"queued", "running", "cancelling"})
    quality_scores = [s["quality_score"] for s in summaries if isinstance(s.get("quality_score"), (int, float))]
    avg_quality = round(sum(quality_scores) / len(quality_scores), 1) if quality_scores else None

    return {
        "overview": {
            "total_analyses": total,
            "completed_analyses": completed,
            "failed_analyses": failed,
            "cancelled_analyses": cancelled,
            "running_analyses": running,
            "average_quality_score": avg_quality,
        },
        "analyses": summaries,
    }


def cancel_analysis(analysis_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Request cooperative cancellation of an active analysis run."""
    cfg = settings or get_settings()
    record = _read_record(analysis_id, cfg)

    if record["status"] not in {"queued", "running"}:
        return {
            "success": False,
            "analysis_id": analysis_id,
            "status": record["status"],
            "message": f"Analysis cannot be cancelled in '{record['status']}' state.",
        }

    event = _CANCEL_EVENTS.get(analysis_id)
    if event is not None:
        event.set()
    record["status"] = "cancelled" if event is None else "cancelling"
    record["error"] = "Cancellation requested by user."
    record["updated_at"] = _now_iso()
    _write_record(record, cfg)

    return {
        "success": True,
        "analysis_id": analysis_id,
        "status": record["status"],
        "message": "Cancellation requested.",
    }


def delete_analysis(analysis_id: str, *, settings: Settings | None = None) -> dict[str, Any]:
    """Delete a persisted analysis record from storage."""
    cfg = settings or get_settings()
    path = _record_path(analysis_id, cfg)
    with _STORE_LOCK:
        if not path.is_file():
            raise AnalysisNotFoundError(f"Analysis '{analysis_id}' was not found.")
        path.unlink()
    _CANCEL_EVENTS.pop(analysis_id, None)
    return {"success": True, "deleted": True, "analysis_id": analysis_id}
