"""LangGraph node functions wrapping existing Perception and Specialist Agents."""

from collections.abc import Callable
from datetime import datetime, timezone
import logging
from pathlib import Path
import time
from typing import Any

from app.agents import (
    AccessibilityAgent,
    ContentArchitectureAgent,
    InterfacePerceptionAgent,
    RecommendationAgent,
    UXHeuristicsAgent,
    UsabilityAgent,
    VisualDesignAgent,
)
from app.browser import run_browser_analysis
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AgentInputError,
    AnalysisCancelledError,
    InvalidLLMResponseError,
    ValidationPipelineError,
)
from app.ocr.ocr_models import OCRExtractionResult
from app.ocr.ocr_service import extract_text
from app.orchestration.error_handler import build_error_record, handle_node_exception
from app.validation import run_validation_pipeline
from app.orchestration.routing import (
    compute_overall_status,
    get_successful_specialist_results,
    has_usable_specialist_results,
)
from app.orchestration.state import (
    ALL_WORKFLOW_AGENTS,
    SPECIALIST_AGENT_NAMES,
    AnalysisState,
)
from app.schemas.perception import PerceptionInput, PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentInput, SpecialistAgentResult
from app.services.agent_credentials import ALL_AI_AGENTS, AgentCredentialManager
from app.services.context_controller import AgentContextController
from app.services.rate_limit_manager import RateLimitManager
from app.vision.image_loader import detect_image_format, verify_image_exists
from app.vision.image_metadata import ImageMetadata, extract_image_metadata
from app.vision.image_quality import analyze_image_quality
from app.vision.image_validator import normalize_format_name

logger = logging.getLogger(__name__)


def _build_specialist_input(state: AnalysisState) -> SpecialistAgentInput:
    """Build a SpecialistAgentInput from shared LangGraph state."""
    metadata = state.get("image_metadata") or {}
    width = metadata.get("width")
    height = metadata.get("height")
    dimensions = (
        {"width": int(width), "height": int(height)}
        if width is not None and height is not None
        else None
    )
    return SpecialistAgentInput(
        image_id=state.get("image_id"),
        image_dimensions=dimensions,
        image_format=metadata.get("format"),
        metadata=state.get("image_metadata"),
        quality=state.get("image_quality"),
        ocr=state.get("ocr_text"),
        perception=state.get("perception_result"),
    )


def _validate_perception_result(raw_or_model: Any) -> PerceptionResult:
    """Validate Perception agent output cleanly as PerceptionResult."""
    if isinstance(raw_or_model, PerceptionResult):
        return raw_or_model
    if isinstance(raw_or_model, dict):
        return PerceptionResult.model_validate(raw_or_model)
    raise InvalidLLMResponseError("Perception agent returned an invalid output type.")


def _validate_specialist_result(agent_name: str, raw_or_model: Any) -> SpecialistAgentResult:
    """Validate Specialist agent output cleanly as SpecialistAgentResult."""
    if isinstance(raw_or_model, SpecialistAgentResult):
        return raw_or_model
    if isinstance(raw_or_model, dict):
        return SpecialistAgentResult.model_validate(raw_or_model)
    raise InvalidLLMResponseError(f"Agent '{agent_name}' returned an invalid output type.")


def build_nodes(
    *,
    agents: dict[str, Any] | None = None,
    settings: Settings | None = None,
    progress_callback: Callable[[str, str], None] | None = None,
    cancel_event: Any | None = None,
) -> dict[str, Callable[[AnalysisState], dict[str, Any]]]:
    """Create LangGraph node callables wired to isolated credentials, Context Controller, and RateLimitManager."""
    cfg = settings or get_settings()
    secret = cfg.get_llm_api_key()
    overrides = agents or {}

    cred_manager = AgentCredentialManager(cfg)
    run_context_controller = AgentContextController(
        max_ocr_elements=cfg.ocr_max_elements,
        max_ocr_chars=cfg.ocr_max_text_chars,
    )
    run_rate_limit_manager = RateLimitManager(
        max_concurrent_per_key=cfg.llm_max_concurrent_per_key,
        max_retries=cfg.llm_max_retries,
    )
    for ai_name in ALL_AI_AGENTS:
        ac = cred_manager.get_agent_config(ai_name)
        run_rate_limit_manager.register_agent(
            ai_name,
            model=ac.model,
            key_fingerprint=ac.key_fingerprint,
            has_dedicated_key=ac.has_dedicated_key,
            input_token_budget=ac.max_input_tokens,
            output_token_budget=ac.max_output_tokens,
            connection_status="configured" if ac.is_configured() else "unconfigured",
        )

    def _notify(step: str, status: str) -> None:
        if progress_callback is not None:
            try:
                progress_callback(step, status)
            except Exception:
                pass

    def _check_cancelled() -> None:
        if cancel_event is not None and getattr(cancel_event, "is_set", None) and cancel_event.is_set():
            raise AnalysisCancelledError()

    def _get_perception_agent() -> Any:
        return overrides.get("perception") or InterfacePerceptionAgent(
            settings=cfg,
            credential=cred_manager.get_agent_config("perception"),
            context_controller=run_context_controller,
            rate_limit_manager=run_rate_limit_manager,
        )

    def _get_specialist_agent(name: str) -> Any:
        if name in overrides and overrides[name] is not None:
            return overrides[name]
        mapping = {
            "visual_design": VisualDesignAgent,
            "usability": UsabilityAgent,
            "accessibility": AccessibilityAgent,
            "ux_heuristics": UXHeuristicsAgent,
            "content_architecture": ContentArchitectureAgent,
            "recommendation": RecommendationAgent,
        }
        return mapping[name](
            settings=cfg,
            credential=cred_manager.get_agent_config(name),
            context_controller=run_context_controller,
            rate_limit_manager=run_rate_limit_manager,
        )

    def perception_node(state: AnalysisState) -> dict[str, Any]:
        """Prepare screenshot metadata/OCR if needed and run InterfacePerceptionAgent."""
        image_id = state.get("image_id") or state.get("workflow_id") or "workflow"
        raw_path = (state.get("screenshot_path") or "").strip()

        try:
            _check_cancelled()
            _notify("image_processing", "running")
            existing_meta = state.get("image_metadata")
            existing_ocr = state.get("ocr_text")
            existing_quality = state.get("image_quality")

            resolved_path: Path | None = Path(raw_path) if raw_path else None
            if existing_meta is None or existing_ocr is None:
                if resolved_path is None:
                    raise AgentInputError("Missing screenshot_path in workflow state.")
                verify_image_exists(resolved_path)
                detected_fmt = detect_image_format(resolved_path)
                if not detected_fmt:
                    raise AgentInputError("Screenshot format could not be identified.")
                allowed = {normalize_format_name(f) for f in cfg.supported_image_formats}
                if normalize_format_name(detected_fmt) not in allowed:
                    raise AgentInputError(f"Unsupported screenshot format '{detected_fmt}'.")

                meta_obj = extract_image_metadata(resolved_path)
                quality_dict = analyze_image_quality(resolved_path)
                ocr_obj = extract_text(
                    resolved_path,
                    language=state.get("ocr_language"),
                    settings=cfg,
                    image_id=image_id,
                )
                meta_dict = meta_obj.to_dict()
                ocr_dict = ocr_obj.model_dump()
            else:
                meta_obj = ImageMetadata(**existing_meta)
                quality_dict = existing_quality
                ocr_obj = OCRExtractionResult.model_validate(existing_ocr)
                meta_dict = existing_meta
                ocr_dict = existing_ocr

            run_context_controller.optimize_ocr(ocr_dict)
            _notify("image_processing", "success")
            _check_cancelled()
            _notify("perception", "running")

            p_input = PerceptionInput.from_sources(
                image_id=image_id,
                metadata=meta_obj,
                ocr=ocr_obj,
                quality=quality_dict,
            )

            agent = _get_perception_agent()
            raw_res = agent.run(
                p_input,
                image_path=resolved_path if resolved_path and resolved_path.is_file() else None,
            )
            validated = _validate_perception_result(raw_res)
            if validated.status == "error":
                raise InvalidLLMResponseError(
                    "; ".join(validated.errors) or "Perception agent returned error status."
                )

            _notify("perception", "success")
            return {
                "image_metadata": meta_dict,
                "image_quality": quality_dict,
                "ocr_text": ocr_dict,
                "perception_result": validated.model_dump(),
                "agent_statuses": {"perception": "success"},
            }
        except Exception as exc:
            _notify("perception", "failed")
            logger.warning("Perception node failed: workflow_id=%s", state.get("workflow_id"))
            return handle_node_exception(
                "perception",
                exc,
                result_key="perception_result",
                stage="perception",
                secret=secret,
            )

    def _make_specialist_node(agent_name: str) -> Callable[[AnalysisState], dict[str, Any]]:
        result_key = f"{agent_name}_result"

        def _specialist_node(state: AnalysisState) -> dict[str, Any]:
            raw_path = (state.get("screenshot_path") or "").strip()
            resolved_path = Path(raw_path) if raw_path else None
            img_arg = resolved_path if resolved_path and resolved_path.is_file() else None

            try:
                _check_cancelled()
                _notify(agent_name, "running")
                agent_input = _build_specialist_input(state)
                agent = _get_specialist_agent(agent_name)
                raw_res = agent.run(agent_input, image_path=img_arg)
                validated = _validate_specialist_result(agent_name, raw_res)
                if validated.status == "error":
                    raise InvalidLLMResponseError(
                        f"Agent '{agent_name}' returned error status."
                    )
                _notify(agent_name, "success")
                return {
                    result_key: validated.model_dump(),
                    "agent_statuses": {agent_name: "success"},
                }
            except Exception as exc:
                _notify(agent_name, "failed")
                logger.warning(
                    "Specialist node failed: agent=%s workflow_id=%s",
                    agent_name,
                    state.get("workflow_id"),
                )
                return handle_node_exception(
                    agent_name,
                    exc,
                    result_key=result_key,
                    stage=agent_name,
                    secret=secret,
                )

        _specialist_node.__name__ = f"{agent_name}_node"
        return _specialist_node

    def browser_node(state: AnalysisState) -> dict[str, Any]:
        """Run optional Playwright browser analysis when website_url is supplied (Mode B)."""
        target_url = (state.get("website_url") or "").strip()
        if not target_url:
            _notify("browser", "skipped")
            return {"browser_result": None}

        try:
            _check_cancelled()
            _notify("browser", "running")
            runner = overrides.get("browser") or run_browser_analysis
            opts = dict(state.get("browser_options") or {})
            if callable(runner):
                try:
                    browser_res = runner(target_url, settings=cfg, **opts)
                except TypeError:
                    browser_res = runner(target_url)
            else:
                browser_res = runner.run(target_url)

            _notify("browser", "success")
            return {
                "browser_result": browser_res,
                "agent_statuses": {"browser": "success"},
            }
        except Exception as exc:
            _notify("browser", "failed")
            logger.warning("Browser analysis failed (preserving screenshot results): url=%s", target_url)
            return handle_node_exception(
                "browser",
                exc,
                result_key="browser_result",
                stage="browser",
                secret=secret,
            )

    def recommendation_node(state: AnalysisState) -> dict[str, Any]:
        """Consolidate successful specialist findings and optional browser evidence."""
        browser_res = state.get("browser_result")
        if not has_usable_specialist_results(state) and browser_res is None:
            _notify("recommendation", "skipped")
            return {
                "recommendation_result": None,
                "agent_statuses": {"recommendation": "skipped"},
            }

        try:
            _check_cancelled()
            _notify("recommendation", "running")
            successful_results = get_successful_specialist_results(state)
            statuses = state.get("agent_statuses", {})
            unavailable = [
                name for name in SPECIALIST_AGENT_NAMES if statuses.get(name) != "success"
            ]

            context_input = _build_specialist_input(state)
            extra = dict(context_input.extra_context or {})
            if unavailable:
                extra["unavailable_specialist_agents"] = unavailable
            if browser_res is not None:
                extra["browser_analysis"] = browser_res
            if extra:
                context_input = context_input.model_copy(update={"extra_context": extra})

            agent = _get_specialist_agent("recommendation")
            raw_res = agent.consolidate(
                successful_results,
                screenshot_context=context_input,
            )
            validated = _validate_specialist_result("recommendation", raw_res)
            if validated.status == "error":
                raise InvalidLLMResponseError("Recommendation agent returned error status.")
            _notify("recommendation", "success")
            return {
                "recommendation_result": validated.model_dump(),
                "agent_statuses": {"recommendation": "success"},
            }
        except Exception as exc:
            _notify("recommendation", "failed")
            logger.warning("Recommendation node failed: workflow_id=%s", state.get("workflow_id"))
            return handle_node_exception(
                "recommendation",
                exc,
                result_key="recommendation_result",
                stage="recommendation",
                secret=secret,
            )

    def validation_node(state: AnalysisState) -> dict[str, Any]:
        """Run Phase 10 validation pipeline while preserving original upstream results."""
        analysis_snapshot = {
            "status": compute_overall_status(state),
            "perception": state.get("perception_result"),
            "ocr_text": state.get("ocr_text"),
            "specialist_results": {
                name: state.get(f"{name}_result") for name in SPECIALIST_AGENT_NAMES
            },
            "browser_analysis": state.get("browser_result"),
            "recommendations": state.get("recommendation_result"),
        }
        try:
            _check_cancelled()
            _notify("validation", "running")
            runner = overrides.get("validation")
            if runner is None:
                val_res = run_validation_pipeline(analysis_snapshot, settings=cfg)
            elif callable(runner):
                val_res = runner(analysis_snapshot)
            else:
                val_res = runner.run(analysis_snapshot)

            if not isinstance(val_res, dict):
                raise ValidationPipelineError("Validation runner returned invalid non-dict output.")

            _notify("validation", "success")
            return {
                "validation_result": val_res,
                "agent_statuses": {"validation": "success"},
            }
        except Exception as exc:
            _notify("validation", "failed")
            logger.warning("Validation node failed (preserving original analysis): workflow_id=%s", state.get("workflow_id"))
            err_rec = build_error_record("validation", exc, stage="validation", secret=secret)
            failure_payload = {
                "validation_status": "failed",
                "overall_quality_score": 0,
                "summary": f"Validation failed while original analysis was preserved: {err_rec['message']}",
                "error": err_rec,
                "metrics": {
                    "total_findings": 0,
                    "validated_findings": 0,
                    "needs_review": 0,
                    "uncertain_findings": 0,
                    "rejected_findings": 0,
                    "duplicate_findings": 0,
                    "average_confidence": 0.0,
                },
                "validated_findings": [],
                "duplicate_groups": [],
                "contradictions": [],
                "recommendation_validation": [],
                "quality_metrics": {},
                "execution_metadata": {"validation_failed": True},
            }
            return {
                "validation_result": failure_payload,
                "agent_statuses": {"validation": "failed"},
                "errors": [err_rec],
            }

    def aggregate_results_node(state: AnalysisState) -> dict[str, Any]:
        """Aggregate all node outputs, execution metadata, and errors into final_result."""
        raw_statuses = dict(state.get("agent_statuses") or {})
        has_url = bool((state.get("website_url") or "").strip())
        tracked_agents = (*ALL_WORKFLOW_AGENTS, "browser") if has_url else ALL_WORKFLOW_AGENTS

        final_statuses: dict[str, str] = {}
        for agent_name in tracked_agents:
            status_val = raw_statuses.get(agent_name, "pending")
            final_statuses[agent_name] = "skipped" if status_val == "pending" else status_val

        overall_status = compute_overall_status(state)
        completed_at = datetime.now(timezone.utc).isoformat()
        started_perf = state.get("started_perf")
        elapsed_s = round(time.perf_counter() - started_perf, 4) if started_perf is not None else 0.0

        perc_result = state.get("perception_result")
        rl_snapshot = run_rate_limit_manager.get_monitoring_snapshot()
        ctx_snapshot = run_context_controller.get_monitoring_snapshot()
        if ctx_snapshot.get("ocr_metrics") is not None:
            ctx_snapshot["ocr_metrics"]["detected_components"] = (
                len(perc_result.get("components") or []) if isinstance(perc_result, dict) else 0
            )
        for agent_row in rl_snapshot["agents"]:
            aname = agent_row["agent_name"]
            if aname in final_statuses:
                agent_row["execution_status"] = final_statuses[aname]

        execution_metadata = {
            "workflow_id": state.get("workflow_id"),
            "mode": "screenshot_and_url" if has_url else "screenshot_only",
            "status": "failed" if overall_status == "failed" else "completed",
            "started_at": state.get("started_at"),
            "completed_at": completed_at,
            "execution_time": max(0.0, elapsed_s),
            "browser": final_statuses.get("browser", "skipped"),
            "validation": final_statuses.get("validation", "skipped"),
            "agents": final_statuses,
            "optimization_metrics": {
                "agents": rl_snapshot["agents"],
                "token_usage": rl_snapshot["token_usage"],
                "rate_limits": rl_snapshot["rate_limits"],
                "context_controller": ctx_snapshot["context_records"],
                "ocr_metrics": ctx_snapshot["ocr_metrics"],
            },
        }

        specialist_results = {
            name: state.get(f"{name}_result") for name in SPECIALIST_AGENT_NAMES
        }
        rec_result = state.get("recommendation_result")
        errors = list(state.get("errors") or [])

        if overall_status == "failed":
            summary = (
                "Workflow failed before specialist analysis could produce usable results."
                if final_statuses.get("perception") == "failed"
                else "All specialist agents failed during workflow execution."
            )
        elif overall_status == "partial_success":
            succeeded = [n for n in SPECIALIST_AGENT_NAMES if final_statuses.get(n) == "success"]
            failed_or_skipped = [
                n for n in (*SPECIALIST_AGENT_NAMES, "recommendation")
                if final_statuses.get(n) in {"failed", "skipped"}
            ]
            summary = (
                f"Partial UI/UX analysis completed ({len(succeeded)}/{len(SPECIALIST_AGENT_NAMES)} "
                f"specialists succeeded; unavailable: {', '.join(failed_or_skipped)})."
            )
        else:
            rec_summary = (
                rec_result.get("summary")
                if isinstance(rec_result, dict) and rec_result.get("summary")
                else "All perception, specialist, and recommendation agents completed successfully."
            )
            summary = str(rec_summary)

        final_result = {
            "status": overall_status,
            "summary": summary,
            "perception": perc_result,
            "specialist_results": specialist_results,
            "browser_analysis": state.get("browser_result"),
            "recommendations": rec_result,
            "validation": state.get("validation_result"),
            "errors": errors,
            "execution_metadata": execution_metadata,
        }

        return {
            "completed_at": completed_at,
            "agent_statuses": final_statuses,
            "execution_status": overall_status,
            "final_result": final_result,
        }

    return {
        "perception": perception_node,
        "visual_design": _make_specialist_node("visual_design"),
        "usability": _make_specialist_node("usability"),
        "accessibility": _make_specialist_node("accessibility"),
        "ux_heuristics": _make_specialist_node("ux_heuristics"),
        "content_architecture": _make_specialist_node("content_architecture"),
        "browser": browser_node,
        "recommendation": recommendation_node,
        "validation": validation_node,
        "aggregate": aggregate_results_node,
    }


_DEFAULT_NODES = build_nodes()

perception_node = _DEFAULT_NODES["perception"]
visual_design_node = _DEFAULT_NODES["visual_design"]
usability_node = _DEFAULT_NODES["usability"]
accessibility_node = _DEFAULT_NODES["accessibility"]
ux_heuristics_node = _DEFAULT_NODES["ux_heuristics"]
content_architecture_node = _DEFAULT_NODES["content_architecture"]
browser_node = _DEFAULT_NODES["browser"]
recommendation_node = _DEFAULT_NODES["recommendation"]
validation_node = _DEFAULT_NODES["validation"]
aggregate_results_node = _DEFAULT_NODES["aggregate"]
