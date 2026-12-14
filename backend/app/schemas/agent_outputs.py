"""Standardized per-agent JSON output schemas, strict validation, safe JSON parsing, and provider compatibility."""

import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.exceptions import InvalidLLMResponseError

logger = logging.getLogger(__name__)

VALID_AGENT_STATUSES: frozenset[str] = frozenset({"success", "partial", "error"})
VALID_SEVERITIES: frozenset[str] = frozenset(
    {"critical", "high", "medium", "low", "info", "informational"}
)
VALID_VERIFICATION_STATUSES: frozenset[str] = frozenset(
    {"confirmed", "needs_review", "insufficient_evidence", "potential_issue"}
)

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

_ALLOWED_TOP_LEVEL_KEYS: dict[str, frozenset[str]] = {
    "perception": frozenset(
        {
            "agent_name",
            "status",
            "image_id",
            "summary",
            "interface_description",
            "platform_hint",
            "interface_regions",
            "main_regions",
            "components",
            "detected_components",
            "uncertainties",
            "uncertain_observations",
            "observations",
            "findings",
            "limitations",
            "errors",
        }
    ),
    "ux_heuristics": frozenset(
        {
            "agent_name",
            "status",
            "summary",
            "heuristic_evaluations",
            "findings",
            "limitations",
            "errors",
        }
    ),
    "_specialist": frozenset(
        {
            "agent_name",
            "status",
            "summary",
            "findings",
            "limitations",
            "errors",
        }
    ),
}

AGENT_CATEGORY_ENUMS: dict[str, tuple[str, ...]] = {
    "visual_design": (
        "visual_hierarchy",
        "color_consistency",
        "typography",
        "spacing_alignment",
        "component_consistency",
        "visual_balance",
    ),
    "usability": (
        "ease_of_use",
        "navigation",
        "unnecessary_interactions",
        "user_flow",
        "button_clarity",
        "information_organization",
    ),
    "accessibility": (
        "text_readability",
        "color_contrast",
        "missing_labels",
        "keyboard_accessibility",
        "color_only_cues",
        "touch_target_size",
    ),
    "ux_heuristics": (
        "visibility_of_system_status",
        "match_real_world",
        "user_control_and_freedom",
        "consistency_and_standards",
        "error_prevention",
        "recognition_rather_than_recall",
        "flexibility_and_efficiency",
        "aesthetic_and_minimalist_design",
        "error_recovery",
        "help_and_documentation",
    ),
    "content_architecture": (
        "content_clarity",
        "text_hierarchy",
        "confusing_labels",
        "information_grouping",
        "missing_or_redundant_info",
        "content_organization",
    ),
    "recommendation": ("prioritized_improvement",),
}


class RawSpecialistFindingSchema(BaseModel):
    """Strict validation model for each raw specialist finding JSON object."""

    model_config = ConfigDict(extra="allow")

    issue: str | None = None
    title: str | None = None
    category: str = Field(default="general", min_length=1)
    severity: Literal["critical", "high", "medium", "low", "info", "informational"] = "medium"
    evidence: str = ""
    recommendation: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    uncertain: bool = False
    verification_status: str | None = None


class RawHeuristicEvaluationSchema(BaseModel):
    """Strict validation model for UXHeuristicsAgent per-heuristic entries."""

    model_config = ConfigDict(extra="allow")

    heuristic_number: int = Field(..., ge=1, le=10)
    heuristic_name: str = Field(..., min_length=1)
    evaluation: str = Field(..., min_length=1)
    detected_issue: str | None = None
    severity: Literal["critical", "high", "medium", "low", "info", "informational"] = "info"
    recommendation: str | None = None
    uncertain: bool = False


class SpecialistRawOutputSchema(BaseModel):
    """Strict output schema for Visual Design, Usability, Accessibility, Content IA, and Recommendation."""

    model_config = ConfigDict(extra="allow")

    agent_name: str | None = None
    status: Literal["success", "partial", "error"] = "success"
    summary: str = Field(..., min_length=1)
    findings: list[RawSpecialistFindingSchema] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class UXHeuristicsRawOutputSchema(SpecialistRawOutputSchema):
    """Strict output schema for UXHeuristicsAgent including per-heuristic evaluations."""

    heuristic_evaluations: list[RawHeuristicEvaluationSchema] = Field(default_factory=list)


class PerceptionRawOutputSchema(BaseModel):
    """Strict output schema for InterfacePerceptionAgent raw LLM output."""

    model_config = ConfigDict(extra="allow")

    agent_name: str | None = None
    status: Literal["success", "partial", "error"] = "success"
    summary: str | None = None
    interface_description: str | dict[str, Any] | None = None
    platform_hint: str | None = None
    interface_regions: list[dict[str, Any]] | None = None
    main_regions: list[dict[str, Any]] | None = None
    components: list[dict[str, Any]] | None = None
    detected_components: list[dict[str, Any]] | None = None
    uncertainties: list[dict[str, Any] | str] | None = None
    uncertain_observations: list[dict[str, Any] | str] | None = None
    observations: list[dict[str, Any] | str] | None = None
    findings: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def get_agent_json_schema(agent_name: str) -> dict[str, Any]:
    """Return canonical Pydantic JSON Schema for the given agent."""
    if agent_name == "perception":
        return PerceptionRawOutputSchema.model_json_schema()
    if agent_name == "ux_heuristics":
        return UXHeuristicsRawOutputSchema.model_json_schema()
    return SpecialistRawOutputSchema.model_json_schema()


def is_reasoning_model(model_name: str | None) -> bool:
    """Return True if the model allocates internal reasoning tokens within max_tokens."""
    lowered = (model_name or "").strip().lower()
    if not lowered:
        return False
    return any(
        marker in lowered
        for marker in ("gpt-oss", "o1", "o3", "o4-mini", "qwq", "deepseek-r1")
    )


def provider_supports_json_schema(provider: str | None, model_name: str | None) -> bool:
    """Return True only when the provider+model reliably enforces json_schema mode."""
    prov = (provider or "").strip().lower()
    model = (model_name or "").strip().lower()
    if prov == "openai" and any(p in model for p in ("gpt-4o", "gpt-4.1", "o3", "o4")):
        return True
    # Groq gpt-oss and general OpenAI-compatible servers use json_object cleanly without schema quirks.
    return False


def build_response_format(
    provider: str | None,
    model_name: str | None,
    agent_name: str,
    *,
    mode: Literal["auto", "json_object", "text"] = "auto",
) -> dict[str, Any] | None:
    """Build a provider-compatible response_format parameter or None for plain JSON prompt mode."""
    if mode == "text":
        return None
    if mode == "auto" and provider_supports_json_schema(provider, model_name):
        return {
            "type": "json_schema",
            "json_schema": {
                "name": f"{agent_name}_output",
                "strict": False,
                "schema": get_agent_json_schema(agent_name),
            },
        }
    return {"type": "json_object"}


def parse_json_object_strict(raw_text: str, *, agent_name: str = "agent") -> dict[str, Any]:
    """Safely extract and parse a complete JSON object from LLM text without inventing data."""
    if not raw_text or not raw_text.strip():
        raise InvalidLLMResponseError(f"Agent '{agent_name}' returned an empty response when JSON was expected.")

    text = _THINK_BLOCK_RE.sub("", raw_text).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise InvalidLLMResponseError(
                f"Agent '{agent_name}' response did not contain a complete JSON object."
            )
        candidate = text[start : end + 1]
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise InvalidLLMResponseError(
                f"Agent '{agent_name}' returned malformed or truncated JSON: {exc.msg}"
            ) from exc

    if not isinstance(parsed, dict):
        raise InvalidLLMResponseError(f"Agent '{agent_name}' JSON root must be an object.")
    return parsed


def validate_agent_json_payload(
    agent_name: str,
    raw: dict[str, Any],
    *,
    strict_severity: bool = True,
) -> dict[str, Any]:
    """Strictly validate structure, required fields, types, enums, and nested items before LangGraph."""
    if not isinstance(raw, dict):
        raise InvalidLLMResponseError(f"Agent '{agent_name}' payload must be a JSON object.")

    allowed_keys = _ALLOWED_TOP_LEVEL_KEYS.get(agent_name, _ALLOWED_TOP_LEVEL_KEYS["_specialist"])
    unexpected = sorted(set(raw.keys()) - allowed_keys)
    if unexpected:
        logger.warning(
            "Agent '%s' emitted unexpected top-level JSON keys=%s; ignoring non-schema keys.",
            agent_name,
            unexpected,
        )

    raw_status = raw.get("status")
    if raw_status is not None:
        if not isinstance(raw_status, str) or raw_status.strip().lower() not in VALID_AGENT_STATUSES:
            raise InvalidLLMResponseError(
                f"Agent '{agent_name}' returned invalid status enum: {raw_status!r}."
            )

    if agent_name == "perception":
        # Perception requires either interface_description or summary (unless status == "error")
        has_desc = bool(raw.get("interface_description") or raw.get("summary"))
        if not has_desc and (str(raw_status or "success").lower() != "error"):
            raise InvalidLLMResponseError(
                "Perception response missing required 'interface_description' or 'summary'."
            )
        try:
            PerceptionRawOutputSchema.model_validate(raw)
        except ValidationError as exc:
            raise InvalidLLMResponseError(
                f"Perception JSON schema validation failed: {exc.errors()[0].get('msg', exc)}"
            ) from exc
        return raw

    # Specialist / UX Heuristics / Recommendation validation
    raw_summary = raw.get("summary")
    if not isinstance(raw_summary, str) or not raw_summary.strip():
        if str(raw_status or "success").lower() != "error":
            raise InvalidLLMResponseError(
                f"Agent '{agent_name}' response missing required non-empty 'summary'."
            )

    raw_findings = raw.get("findings")
    if raw_findings is not None and not isinstance(raw_findings, list):
        raise InvalidLLMResponseError(f"Agent '{agent_name}' field 'findings' must be a JSON array.")

    for idx, item in enumerate(raw_findings or []):
        if not isinstance(item, dict):
            raise InvalidLLMResponseError(
                f"Agent '{agent_name}' finding[{idx}] must be a JSON object."
            )
        issue_text = item.get("issue") or item.get("title")
        if not isinstance(issue_text, str) or not issue_text.strip():
            raise InvalidLLMResponseError(
                f"Agent '{agent_name}' finding[{idx}] missing required non-empty 'issue'."
            )
        sev = item.get("severity")
        if sev is not None:
            if not isinstance(sev, str):
                raise InvalidLLMResponseError(
                    f"Agent '{agent_name}' finding[{idx}] severity must be a string, got {type(sev).__name__}."
                )
            if sev.strip().lower() not in VALID_SEVERITIES:
                if strict_severity:
                    raise InvalidLLMResponseError(
                        f"Agent '{agent_name}' finding[{idx}] has invalid severity enum: {sev!r}."
                    )
                logger.warning(
                    "Agent '%s' finding[%d] used non-standard severity=%r; normalizing to 'info'.",
                    agent_name,
                    idx,
                    sev,
                )
        conf = item.get("confidence")
        if conf is not None:
            if isinstance(conf, bool):
                raise InvalidLLMResponseError(
                    f"Agent '{agent_name}' finding[{idx}] confidence must be numeric, not boolean."
                )
            try:
                conf_val = float(conf)
            except (TypeError, ValueError) as exc:
                raise InvalidLLMResponseError(
                    f"Agent '{agent_name}' finding[{idx}] has non-numeric confidence: {conf!r}."
                ) from exc
            if not 0.0 <= conf_val <= 1.0:
                raise InvalidLLMResponseError(
                    f"Agent '{agent_name}' finding[{idx}] confidence {conf_val} is outside [0.0, 1.0]."
                )

    schema_cls = UXHeuristicsRawOutputSchema if agent_name == "ux_heuristics" else SpecialistRawOutputSchema
    normalized = dict(raw)
    if normalized.get("status") and isinstance(normalized["status"], str):
        normalized["status"] = normalized["status"].strip().lower()
    if normalized.get("summary") is None and normalized.get("status") == "error":
        normalized["summary"] = f"{agent_name} returned an error status."
    if isinstance(normalized.get("findings"), list):
        norm_findings = []
        for f in normalized["findings"]:
            if isinstance(f, dict):
                fc = dict(f)
                if isinstance(fc.get("severity"), str):
                    low_sev = fc["severity"].strip().lower()
                    fc["severity"] = low_sev if low_sev in VALID_SEVERITIES else "info"
                norm_findings.append(fc)
            else:
                norm_findings.append(f)
        normalized["findings"] = norm_findings
    if agent_name == "ux_heuristics" and isinstance(normalized.get("heuristic_evaluations"), list):
        norm_h = []
        for h in normalized["heuristic_evaluations"]:
            if isinstance(h, dict):
                hc = dict(h)
                if isinstance(hc.get("severity"), str):
                    low_sev = hc["severity"].strip().lower()
                    hc["severity"] = low_sev if low_sev in VALID_SEVERITIES else "info"
                norm_h.append(hc)
            else:
                norm_h.append(h)
        normalized["heuristic_evaluations"] = norm_h

    try:
        schema_cls.model_validate(normalized)
    except ValidationError as exc:
        raise InvalidLLMResponseError(
            f"Agent '{agent_name}' JSON schema validation failed: {exc.errors()[0].get('msg', exc)}"
        ) from exc

    return normalized
