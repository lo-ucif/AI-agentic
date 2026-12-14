"""Centralized Agent Context Controller enforcing per-agent schemas, filtering, and token budgets."""

from dataclasses import dataclass, field
import json
import math
import threading
from typing import Any

from app.ocr.ocr_optimizer import optimize_ocr_result


def estimate_tokens(payload: Any) -> int:
    """Estimate token count conservatively (~4 characters per token) for compact JSON."""
    if payload is None:
        return 0
    if isinstance(payload, str):
        serialized = payload
    else:
        serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str)
    return max(1, math.ceil(len(serialized) / 4))


def _truncate_str(text: Any, max_len: int) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max(1, max_len - 3)]}..."


@dataclass(frozen=True, slots=True)
class AgentContextSpec:
    """Defines strictly allowed fields and OCR roles per specialized agent."""

    agent_name: str
    default_token_budget: int
    allowed_ocr_roles: frozenset[str]
    max_ocr_items: int
    max_components: int
    include_quality_metrics: bool = False
    include_regions: bool = True
    requires_vision_image: bool = False


_DEFAULT_SPECS: dict[str, AgentContextSpec] = {
    "perception": AgentContextSpec(
        agent_name="perception",
        default_token_budget=1800,
        allowed_ocr_roles=frozenset(
            {"heading", "button_or_cta", "form_label", "navigation", "error_or_status", "body_text"}
        ),
        max_ocr_items=50,
        max_components=0,
        include_quality_metrics=False,
        include_regions=False,
        requires_vision_image=True,
    ),
    "visual_design": AgentContextSpec(
        agent_name="visual_design",
        default_token_budget=1200,
        allowed_ocr_roles=frozenset({"heading", "button_or_cta"}),
        max_ocr_items=16,
        max_components=24,
        include_quality_metrics=True,
        include_regions=True,
        requires_vision_image=True,
    ),
    "usability": AgentContextSpec(
        agent_name="usability",
        default_token_budget=1200,
        allowed_ocr_roles=frozenset({"navigation", "button_or_cta", "error_or_status"}),
        max_ocr_items=20,
        max_components=24,
        include_quality_metrics=False,
        include_regions=True,
        requires_vision_image=False,
    ),
    "accessibility": AgentContextSpec(
        agent_name="accessibility",
        default_token_budget=1200,
        allowed_ocr_roles=frozenset({"form_label", "button_or_cta", "error_or_status", "heading"}),
        max_ocr_items=24,
        max_components=24,
        include_quality_metrics=True,
        include_regions=False,
        requires_vision_image=True,
    ),
    "ux_heuristics": AgentContextSpec(
        agent_name="ux_heuristics",
        default_token_budget=1300,
        allowed_ocr_roles=frozenset({"navigation", "button_or_cta", "error_or_status", "heading"}),
        max_ocr_items=22,
        max_components=20,
        include_quality_metrics=False,
        include_regions=True,
        requires_vision_image=False,
    ),
    "content_architecture": AgentContextSpec(
        agent_name="content_architecture",
        default_token_budget=1200,
        allowed_ocr_roles=frozenset({"heading", "navigation", "form_label", "body_text"}),
        max_ocr_items=30,
        max_components=18,
        include_quality_metrics=False,
        include_regions=True,
        requires_vision_image=False,
    ),
    "recommendation": AgentContextSpec(
        agent_name="recommendation",
        default_token_budget=1600,
        allowed_ocr_roles=frozenset(),
        max_ocr_items=0,
        max_components=0,
        include_quality_metrics=False,
        include_regions=False,
        requires_vision_image=False,
    ),
}


@dataclass
class ControlledContextResult:
    """Compact, validated JSON payload plus context optimization telemetry."""

    agent_name: str
    payload: dict[str, Any]
    serialized_json: str
    payload_bytes: int
    estimated_tokens: int
    token_budget: int
    filtered_items_count: int
    removed_duplicates: int
    shrink_level: int
    validation_status: str

    def to_audit_dict(self) -> dict[str, Any]:
        util = (
            round(min(100.0, (self.estimated_tokens / self.token_budget) * 100.0), 1)
            if self.token_budget > 0
            else 0.0
        )
        return {
            "agent_name": self.agent_name,
            "payload_bytes": self.payload_bytes,
            "estimated_tokens": self.estimated_tokens,
            "token_budget": self.token_budget,
            "budget_utilization_pct": util,
            "filtered_items_count": self.filtered_items_count,
            "removed_duplicates": self.removed_duplicates,
            "shrink_level": self.shrink_level,
            "validation_status": self.validation_status,
        }


class AgentContextController:
    """Filters, deduplicates, compacts, and validates inputs per agent before LLM calls."""

    def __init__(self, *, max_ocr_elements: int = 60, max_ocr_chars: int = 2500) -> None:
        self._lock = threading.RLock()
        self._max_ocr_elements = max_ocr_elements
        self._max_ocr_chars = max_ocr_chars
        self._audit_records: dict[str, dict[str, Any]] = {}
        self._ocr_metrics: dict[str, Any] | None = None

    def get_spec(self, agent_name: str) -> AgentContextSpec:
        return _DEFAULT_SPECS.get(
            agent_name,
            AgentContextSpec(
                agent_name=agent_name,
                default_token_budget=1200,
                allowed_ocr_roles=frozenset({"heading", "button_or_cta", "form_label"}),
                max_ocr_items=20,
                max_components=20,
            ),
        )

    def optimize_ocr(self, raw_ocr: dict[str, Any] | None) -> dict[str, Any]:
        """Optimize OCR once and store metrics for dashboard monitoring."""
        if isinstance(raw_ocr, dict) and "elements" in raw_ocr and "metrics" in raw_ocr:
            with self._lock:
                self._ocr_metrics = dict(raw_ocr["metrics"])
            return raw_ocr

        optimized = optimize_ocr_result(
            raw_ocr,
            max_elements=self._max_ocr_elements,
            max_text_chars=self._max_ocr_chars,
        )
        with self._lock:
            self._ocr_metrics = dict(optimized["metrics"])
        return optimized

    def _compact_components(
        self,
        perception: dict[str, Any] | None,
        spec: AgentContextSpec,
        *,
        limit: int,
        include_bboxes: bool,
    ) -> tuple[list[dict[str, Any]], int, int]:
        if not isinstance(perception, dict) or limit <= 0:
            return [], 0, 0
        raw_comps = perception.get("components") or []
        seen: set[tuple[str, str]] = set()
        kept: list[dict[str, Any]] = []
        dups = 0
        filtered = 0

        for comp in raw_comps:
            if not isinstance(comp, dict):
                continue
            ctype = str(comp.get("type") or "other")
            label = _truncate_str(comp.get("label") or comp.get("visible_text") or "", 60)

            # Filter role-irrelevant noise components cleanly per specialist domain
            if spec.agent_name == "usability" and ctype in {"paragraph", "image"}:
                filtered += 1
                continue
            if spec.agent_name == "accessibility" and ctype in {"container"}:
                filtered += 1
                continue

            sig = (ctype, label.lower())
            if label and sig in seen:
                dups += 1
                continue
            seen.add(sig)

            entry: dict[str, Any] = {"id": comp.get("id"), "type": ctype}
            if label:
                entry["label"] = label
            if include_bboxes and isinstance(comp.get("bounding_box"), dict):
                b = comp["bounding_box"]
                entry["bbox"] = [
                    int(b.get("x", 0)),
                    int(b.get("y", 0)),
                    int(b.get("width", 1)),
                    int(b.get("height", 1)),
                ]
            kept.append(entry)
            if len(kept) >= limit:
                filtered += max(0, len(raw_comps) - len(kept) - dups - filtered)
                break

        return kept, filtered, dups

    def _compact_recommendation_upstream(
        self,
        extra_context: dict[str, Any] | None,
        *,
        max_findings_per_agent: int,
        str_limit: int,
    ) -> tuple[dict[str, Any], int, int]:
        """Project upstream specialist & browser results into minimal JSON without duplicates."""
        if not isinstance(extra_context, dict):
            return {}, 0, 0

        upstream = extra_context.get("upstream_agent_results") or []
        seen_issues: set[str] = set()
        dups = 0
        filtered = 0
        compact_findings: list[dict[str, Any]] = []

        for agent_res in upstream:
            if not isinstance(agent_res, dict):
                continue
            agent_name = str(agent_res.get("agent_name") or "unknown")
            for f in (agent_res.get("findings") or [])[:max_findings_per_agent]:
                if not isinstance(f, dict):
                    continue
                issue = _truncate_str(f.get("issue") or "", str_limit)
                norm = issue.lower()
                if norm in seen_issues:
                    dups += 1
                    continue
                seen_issues.add(norm)
                compact_findings.append(
                    {
                        "agent": agent_name,
                        "issue": issue,
                        "cat": str(f.get("category") or "general"),
                        "sev": str(f.get("severity") or "medium"),
                        "conf": f.get("confidence", 0.5),
                        "hint": _truncate_str(f.get("recommendation") or "", str_limit),
                    }
                )
            extra_len = max(0, len(agent_res.get("findings") or []) - max_findings_per_agent)
            filtered += extra_len

        projected: dict[str, Any] = {"upstream_agent_results": compact_findings}
        if extra_context.get("unavailable_specialist_agents"):
            projected["unavailable_agents"] = list(extra_context["unavailable_specialist_agents"])

        browser = extra_context.get("browser_analysis")
        if isinstance(browser, dict) and browser.get("status") == "success":
            projected["browser_summary"] = {
                "url": (browser.get("page_info") or {}).get("url"),
                "failed_links": [
                    {"label": n.get("label"), "status": n.get("status"), "http": n.get("http_status")}
                    for n in (browser.get("navigation_results") or [])
                    if isinstance(n, dict) and n.get("status") != "ok"
                ][:8],
                "form_issues": [
                    {"form": fm.get("form_selector"), "issues": [i.get("issue") for i in (fm.get("issues") or [])[:3]]}
                    for fm in (browser.get("form_results") or [])
                    if isinstance(fm, dict) and fm.get("issues")
                ][:6],
                "no_change_buttons": [
                    it.get("element")
                    for it in (browser.get("interactions") or [])
                    if isinstance(it, dict) and it.get("status") == "no_observable_change"
                ][:6],
                "console_errors": len(browser.get("console_errors") or []),
                "network_errors": len(browser.get("network_errors") or []),
            }
            # Count raw element DOM records filtered out vs summary
            raw_elems = browser.get("elements") or {}
            if isinstance(raw_elems, dict):
                filtered += sum(len(v) for v in raw_elems.values() if isinstance(v, list))

        return projected, filtered, dups

    def build_context(
        self,
        agent_name: str,
        *,
        image_id: str | None = None,
        image_dimensions: dict[str, int] | None = None,
        image_format: str | None = None,
        quality: dict[str, Any] | None = None,
        ocr: dict[str, Any] | None = None,
        perception: dict[str, Any] | None = None,
        extra_context: dict[str, Any] | None = None,
        vision_enabled: bool = False,
        token_budget: int | None = None,
        shrink_level: int = 0,
    ) -> ControlledContextResult:
        """Build a strictly isolated, compact JSON context payload respecting token_budget."""
        spec = self.get_spec(agent_name)
        budget = token_budget or spec.default_token_budget
        # Progressive budget reduction factor on HTTP 413 retries
        effective_budget = max(250, int(budget * (1.0 if shrink_level == 0 else (0.55 if shrink_level == 1 else 0.30))))

        ocr_scale = 1.0 if shrink_level == 0 else (0.5 if shrink_level == 1 else 0.25)
        comp_scale = 1.0 if shrink_level == 0 else (0.5 if shrink_level == 1 else 0.25)
        str_cap = 180 if shrink_level == 0 else (110 if shrink_level == 1 else 70)
        include_bboxes = shrink_level < 2

        filtered_count = 0
        removed_dups = 0

        payload: dict[str, Any] = {
            "agent": agent_name,
            "vision": vision_enabled,
        }
        if image_id:
            payload["image_id"] = image_id
        if image_dimensions:
            payload["dims"] = image_dimensions
        if agent_name == "perception" and image_format:
            payload["fmt"] = image_format

        # Quality filtering
        if quality and isinstance(quality, dict):
            warnings = list(quality.get("warnings") or [])
            if agent_name == "perception":
                if warnings:
                    payload["quality_warnings"] = warnings[:4]
            elif spec.include_quality_metrics:
                payload["visual_quality"] = {
                    "brightness": (quality.get("brightness") or {}).get("level"),
                    "contrast": (quality.get("contrast") or {}).get("level"),
                    "blur": (quality.get("blur") or {}).get("level"),
                    "warnings": warnings[:3],
                }
            else:
                filtered_count += len(quality)

        # Perception projection (never forwards full report or redundant limitations)
        if perception and isinstance(perception, dict) and agent_name != "perception":
            if perception.get("interface_description"):
                payload["interface"] = _truncate_str(perception["interface_description"], str_cap)
            if spec.include_regions and perception.get("interface_regions"):
                max_regs = max(2, int(8 * comp_scale))
                payload["regions"] = [
                    {
                        "name": r.get("name"),
                        **(
                            {
                                "bbox": [
                                    int(r["bounding_box"].get("x", 0)),
                                    int(r["bounding_box"].get("y", 0)),
                                    int(r["bounding_box"].get("width", 1)),
                                    int(r["bounding_box"].get("height", 1)),
                                ]
                            }
                            if include_bboxes and isinstance(r.get("bounding_box"), dict)
                            else {}
                        ),
                    }
                    for r in (perception.get("interface_regions") or [])[:max_regs]
                    if isinstance(r, dict)
                ]
            comps, c_filt, c_dup = self._compact_components(
                perception,
                spec,
                limit=int(spec.max_components * comp_scale),
                include_bboxes=include_bboxes,
            )
            if comps:
                payload["components"] = comps
            filtered_count += c_filt
            removed_dups += c_dup

        # OCR filtering per agent domain role
        if ocr and spec.allowed_ocr_roles and spec.max_ocr_items > 0:
            optimized = self.optimize_ocr(ocr)
            removed_dups += int(optimized["metrics"].get("removed_duplicates", 0))
            filtered_count += int(optimized["metrics"].get("removed_noise", 0))
            max_ocr = max(3, int(spec.max_ocr_items * ocr_scale))
            role_matched: list[dict[str, Any]] = []
            for el in optimized["elements"]:
                if el.get("role") not in spec.allowed_ocr_roles:
                    filtered_count += 1
                    continue
                item: dict[str, Any] = {
                    "t": _truncate_str(el.get("text"), 80),
                    "role": el.get("role"),
                }
                if agent_name == "perception":
                    item["c"] = el.get("confidence")
                if include_bboxes and isinstance(el.get("bounding_box"), dict):
                    bx = el["bounding_box"]
                    item["b"] = [bx["x"], bx["y"], bx["width"], bx["height"]]
                role_matched.append(item)
                if len(role_matched) >= max_ocr:
                    filtered_count += max(0, len(optimized["elements"]) - len(role_matched))
                    break
            payload["ocr_elements"] = role_matched
        elif ocr:
            filtered_count += len((ocr or {}).get("detected_elements") or [])

        # Recommendation upstream projection + custom extra_context (excluding verbose dumps)
        if agent_name == "recommendation":
            rec_proj, r_filt, r_dup = self._compact_recommendation_upstream(
                extra_context,
                max_findings_per_agent=8 if shrink_level == 0 else (4 if shrink_level == 1 else 2),
                str_limit=str_cap,
            )
            payload.update(rec_proj)
            filtered_count += r_filt
            removed_dups += r_dup
        elif extra_context and isinstance(extra_context, dict):
            # Preserve lightweight non-agent extra cues if passed explicitly
            safe_extra = {
                k: v for k, v in extra_context.items() if k not in {"upstream_agent_results", "conversation_history"}
            }
            if safe_extra:
                payload["extra"] = safe_extra

        # Enforce token budget strictly by trimming largest list fields if over budget
        serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str)
        est = estimate_tokens(serialized)
        validation_status = "validated"

        trim_keys = ("ocr_elements", "components", "regions", "upstream_agent_results")
        while est > effective_budget:
            trimmed_any = False
            for k in trim_keys:
                if isinstance(payload.get(k), list) and len(payload[k]) > 1:
                    drop = max(1, len(payload[k]) // 4)
                    payload[k] = payload[k][:-drop]
                    filtered_count += drop
                    trimmed_any = True
                    validation_status = "trimmed_to_budget"
                    break
            if not trimmed_any:
                break
            serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str)
            est = estimate_tokens(serialized)

        result = ControlledContextResult(
            agent_name=agent_name,
            payload=payload,
            serialized_json=serialized,
            payload_bytes=len(serialized.encode("utf-8")),
            estimated_tokens=est,
            token_budget=effective_budget,
            filtered_items_count=filtered_count,
            removed_duplicates=removed_dups,
            shrink_level=shrink_level,
            validation_status=validation_status,
        )
        with self._lock:
            self._audit_records[agent_name] = result.to_audit_dict()
        return result

    def get_monitoring_snapshot(self) -> dict[str, Any]:
        """Return real context controller & OCR optimization metrics for monitoring."""
        with self._lock:
            return {
                "context_records": [
                    self._audit_records[k]
                    for k in sorted(self._audit_records.keys())
                ],
                "ocr_metrics": dict(self._ocr_metrics) if self._ocr_metrics else None,
            }
