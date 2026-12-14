"""Reusable BaseAgent for all Phase 07 specialist UI/UX analysis agents."""

import hashlib
import json
import logging
from pathlib import Path
import time
from typing import Any

from pydantic import ValidationError

from app.agents.perception_agent import (
    _encode_image_data_url,
    _extract_json_payload,
    model_supports_vision,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AgentInputError,
    InvalidLLMResponseError,
    LLMError,
    LLMProviderError,
    LLMRequestTooLargeError,
    VisionNotSupportedError,
)
from app.prompts import load_system_prompt
from app.schemas.perception import PerceptionInput, PerceptionResult
from app.schemas.specialist_agents import (
    ExecutionMetadata,
    HeuristicEvaluationItem,
    SpecialistAgentInput,
    SpecialistAgentResult,
    SpecialistFinding,
    SpecialistSeverity,
)
from app.services.agent_credentials import AgentCredentialConfig, AgentCredentialManager
from app.services.context_controller import AgentContextController
from app.services.llm_client import LLMClient
from app.services.rate_limit_manager import RateLimitManager

logger = logging.getLogger(__name__)

_SEVERITY_MAP: dict[str, SpecialistSeverity] = {
    "critical": "critical",
    "high": "high",
    "medium": "medium",
    "low": "low",
    "info": "info",
    "informational": "info",
}


def _normalize_severity(raw_severity: Any) -> SpecialistSeverity:
    """Normalize severity text to one of the five Phase 07 severity levels."""
    if not isinstance(raw_severity, str):
        return "medium"
    cleaned = raw_severity.strip().lower()
    return _SEVERITY_MAP.get(cleaned, "info")


def _parse_confidence(raw_conf: Any, *, label: str) -> float:
    """Validate confidence strictly within [0.0, 1.0]."""
    if raw_conf is None:
        return 0.5
    try:
        value = float(raw_conf)
    except (TypeError, ValueError) as exc:
        raise InvalidLLMResponseError(f"Non-numeric confidence value for {label}.") from exc
    if not 0.0 <= value <= 1.0:
        raise InvalidLLMResponseError(
            f"Confidence value {value} for {label} is outside [0.0, 1.0]."
        )
    return round(value, 4)


class BaseAgent:
    """Shared execution lifecycle for specialist UI/UX agents."""

    agent_name: str = "base"
    prompt_name: str = ""
    requires_screenshot_context: bool = True

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        settings: Settings | None = None,
        *,
        credential: AgentCredentialConfig | None = None,
        context_controller: AgentContextController | None = None,
        rate_limit_manager: RateLimitManager | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._llm_client = llm_client
        self._credential = credential or AgentCredentialManager(self._settings).get_agent_config(
            self.agent_name
        )
        self._context_controller = context_controller or AgentContextController(
            max_ocr_elements=self._settings.ocr_max_elements,
            max_ocr_chars=self._settings.ocr_max_text_chars,
        )
        self._rate_limit_manager = rate_limit_manager

    def _get_llm_client(self) -> LLMClient:
        if self._llm_client is None:
            self._llm_client = LLMClient(
                settings=self._settings,
                agent_name=self.agent_name,
                credential=self._credential,
                rate_limit_manager=self._rate_limit_manager,
            )
        return self._llm_client

    def load_prompt(self) -> str:
        """Load the agent's independent System Prompt via Phase 05 prompt_loader."""
        if not self.prompt_name:
            raise ValueError(f"prompt_name is not configured for agent '{self.agent_name}'.")
        return load_system_prompt(self.prompt_name)

    def _coerce_input(
        self,
        agent_input: SpecialistAgentInput | PerceptionInput | PerceptionResult | dict[str, Any] | None,
        *,
        image_path: Path | None = None,
    ) -> SpecialistAgentInput:
        """Normalize supported input structures and ensure required context exists."""
        if agent_input is None:
            coerced = SpecialistAgentInput()
        elif isinstance(agent_input, SpecialistAgentInput):
            coerced = agent_input
        elif isinstance(agent_input, PerceptionInput):
            coerced = SpecialistAgentInput(
                image_id=agent_input.image_id,
                image_dimensions=agent_input.image_dimensions.model_dump(),
                image_format=agent_input.image_format,
                metadata=agent_input.metadata,
                quality=agent_input.quality,
                ocr=agent_input.ocr.model_dump(),
            )
        elif isinstance(agent_input, PerceptionResult):
            coerced = SpecialistAgentInput(
                image_id=agent_input.image_id,
                perception=agent_input.model_dump(),
            )
        elif isinstance(agent_input, dict):
            coerced = SpecialistAgentInput.model_validate(agent_input)
        else:
            raise AgentInputError(f"Unsupported input type for agent '{self.agent_name}'.")

        if self.requires_screenshot_context and not coerced.has_screenshot_context() and image_path is None:
            raise AgentInputError(
                f"Agent '{self.agent_name}' requires screenshot information "
                "(image_dimensions, metadata, quality, OCR, perception data, or image_path)."
            )
        return coerced

    def build_user_prompt(
        self,
        agent_input: SpecialistAgentInput,
        *,
        vision_enabled: bool,
        shrink_level: int = 0,
    ) -> str:
        """Prepare compact, role-filtered, token-budgeted JSON context for the LLM."""
        controlled = self._context_controller.build_context(
            self.agent_name,
            image_id=agent_input.image_id,
            image_dimensions=agent_input.image_dimensions,
            image_format=agent_input.image_format,
            quality=agent_input.quality,
            ocr=agent_input.ocr,
            perception=agent_input.perception,
            extra_context=agent_input.extra_context,
            vision_enabled=vision_enabled,
            token_budget=self._credential.max_input_tokens,
            shrink_level=shrink_level,
        )

        mode_note = (
            "A screenshot image is attached alongside the structured data."
            if vision_enabled
            else (
                "No screenshot image is attached (text-only model). Base your analysis on the "
                "available OCR, metadata, and perception data, and mark any finding that cannot "
                "be visually verified as uncertain=true."
            )
        )
        return f"{mode_note}\n\nINPUT_DATA:\n{controlled.serialized_json}"

    def run(
        self,
        agent_input: SpecialistAgentInput | PerceptionInput | PerceptionResult | dict[str, Any] | None = None,
        *,
        image_path: Path | None = None,
        model: str | None = None,
        use_vision: bool | None = None,
    ) -> SpecialistAgentResult:
        """Execute the specialist agent end-to-end with isolated keys, context budgets, and 413 recovery."""
        started_at = time.perf_counter()
        target_model = (model or self._credential.model or self._settings.llm_model).strip()
        logger.info("Specialist agent execution started: agent=%s", self.agent_name)

        if self._rate_limit_manager is not None:
            self._rate_limit_manager.register_agent(
                self.agent_name,
                model=target_model,
                key_fingerprint=self._credential.key_fingerprint,
                has_dedicated_key=self._credential.has_dedicated_key,
                input_token_budget=self._credential.max_input_tokens,
                output_token_budget=self._credential.max_output_tokens,
                connection_status="configured" if self._credential.is_configured() else "unconfigured",
            )
            self._rate_limit_manager.record_agent_status(self.agent_name, status="running")

        try:
            coerced_input = self._coerce_input(agent_input, image_path=image_path)
            system_prompt = self.load_prompt()
            spec = self._context_controller.get_spec(self.agent_name)
            logger.info(
                "System prompt loaded: agent=%s prompt=%s chars=%d",
                self.agent_name,
                self.prompt_name,
                len(system_prompt),
            )

            vision_capable = model_supports_vision(target_model, self._settings)
            if use_vision is True and not vision_capable:
                raise VisionNotSupportedError(
                    f"Configured model '{target_model or 'unknown'}' does not support vision inputs."
                )
            if use_vision is True and image_path is None:
                raise VisionNotSupportedError("Image file path is required when use_vision=True.")

            vision_enabled = (
                bool(use_vision)
                if use_vision is not None
                else (vision_capable and image_path is not None and spec.requires_vision_image)
            )

            client = self._get_llm_client()
            completion = None
            last_413_exc: LLMRequestTooLargeError | None = None

            for shrink_level in (0, 1, 2):
                # On HTTP 413 retry, strip vision attachment first if present, and compact JSON context
                effective_vision = vision_enabled and shrink_level == 0
                user_prompt = self.build_user_prompt(
                    coerced_input,
                    vision_enabled=effective_vision,
                    shrink_level=shrink_level,
                )

                if effective_vision and image_path is not None:
                    data_url = _encode_image_data_url(image_path, coerced_input.image_format)
                    user_message: dict[str, Any] = {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_prompt},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    }
                else:
                    user_message = {"role": "user", "content": user_prompt}

                messages: list[dict[str, Any]] = [
                    {"role": "system", "content": system_prompt},
                    user_message,
                ]

                digest = hashlib.sha256(f"{system_prompt}\n{user_prompt}".encode("utf-8")).hexdigest()
                if self._rate_limit_manager is not None and not effective_vision:
                    cached = self._rate_limit_manager.lookup_cache(
                        self.agent_name, target_model or client.default_model, digest
                    )
                    if cached is not None:
                        completion = cached
                        break

                logger.info(
                    "Specialist LLM request started: agent=%s model=%s vision_enabled=%s shrink_level=%d",
                    self.agent_name,
                    target_model or client.default_model,
                    effective_vision,
                    shrink_level,
                )

                try:
                    completion = client.chat_completion(
                        messages,
                        model=model,
                        max_tokens=self._credential.max_output_tokens,
                        response_format={"type": "json_object"},
                    )
                    if self._rate_limit_manager is not None and not effective_vision:
                        self._rate_limit_manager.store_cache(
                            self.agent_name, target_model or client.default_model, digest, completion
                        )
                    break
                except LLMRequestTooLargeError as exc:
                    last_413_exc = exc
                    if shrink_level >= 2:
                        raise
                    if self._rate_limit_manager is not None:
                        if self._llm_client is not None:
                            self._rate_limit_manager.record_http_413(
                                self.agent_name, self._credential.key_fingerprint, exc.message
                            )
                        self._rate_limit_manager.record_retry(
                            self.agent_name, reason=f"http_413_shrink_level_{shrink_level + 1}"
                        )
                    logger.warning(
                        "HTTP 413 for agent=%s; rebuilding smaller context (shrink_level=%d)",
                        self.agent_name,
                        shrink_level + 1,
                    )
                    continue
                except LLMProviderError as exc:
                    lowered_err = exc.message.lower()
                    if (
                        "response_format" in lowered_err
                        or "json_object" in lowered_err
                        or "failed to generate json" in lowered_err
                    ):
                        completion = client.chat_completion(
                            messages,
                            model=model,
                            max_tokens=self._credential.max_output_tokens,
                        )
                        break
                    raise

            if completion is None:
                if last_413_exc is not None:
                    raise last_413_exc
                raise InvalidLLMResponseError(f"Agent '{self.agent_name}' received no completion.")

            logger.info(
                "Specialist LLM response received: agent=%s model=%s chars=%d",
                self.agent_name,
                completion.model,
                len(completion.content),
            )

            raw_json = _extract_json_payload(completion.content)
            elapsed_s = round(time.perf_counter() - started_at, 4)

            if self._rate_limit_manager is not None:
                self._rate_limit_manager.record_completion_usage(
                    self.agent_name,
                    input_tokens=completion.input_tokens,
                    output_tokens=completion.output_tokens,
                    latency_ms=elapsed_s * 1000.0,
                )
                self._rate_limit_manager.record_agent_status(self.agent_name, status="success")

            result = self._parse_result(
                raw_json,
                model_used=completion.model,
                execution_time=max(0.0, elapsed_s),
                vision_used=vision_enabled,
                input_tokens=completion.input_tokens,
                output_tokens=completion.output_tokens,
            )

            logger.info(
                "Specialist agent completed: agent=%s status=%s findings=%d elapsed=%.4fs",
                self.agent_name,
                result.status,
                len(result.findings),
                result.execution_metadata.execution_time,
            )
            return result

        except (AgentInputError, LLMError) as exc:
            if self._rate_limit_manager is not None:
                self._rate_limit_manager.record_agent_status(
                    self.agent_name,
                    status="failed",
                    error=getattr(exc, "message", str(exc)),
                )
            logger.warning(
                "Specialist agent failed: agent=%s error_code=%s",
                self.agent_name,
                getattr(exc, "error_code", type(exc).__name__),
            )
            raise
        except Exception as exc:
            if self._rate_limit_manager is not None:
                self._rate_limit_manager.record_agent_status(
                    self.agent_name,
                    status="failed",
                    error=str(exc),
                )
            logger.exception("Unexpected error in specialist agent=%s", self.agent_name)
            raise

    def _parse_result(
        self,
        raw: dict[str, Any],
        *,
        model_used: str,
        execution_time: float,
        vision_used: bool,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> SpecialistAgentResult:
        """Validate and normalize raw LLM JSON into SpecialistAgentResult."""
        raw_findings = raw.get("findings")
        if raw_findings is None:
            raw_findings = []
        if not isinstance(raw_findings, list):
            raise InvalidLLMResponseError(f"Agent '{self.agent_name}' returned non-list findings.")

        findings: list[SpecialistFinding] = []
        for idx, item in enumerate(raw_findings, start=1):
            if not isinstance(item, dict):
                raise InvalidLLMResponseError(
                    f"Agent '{self.agent_name}' finding #{idx} must be a JSON object."
                )
            try:
                findings.append(
                    SpecialistFinding(
                        issue=str(item.get("issue") or item.get("title") or "").strip(),
                        category=str(item.get("category") or "general").strip(),
                        severity=_normalize_severity(item.get("severity")),
                        evidence=str(item.get("evidence") or "").strip(),
                        recommendation=str(item.get("recommendation") or "").strip(),
                        confidence=_parse_confidence(
                            item.get("confidence"),
                            label=f"{self.agent_name}.findings[{idx - 1}]",
                        ),
                        uncertain=bool(
                            item.get("uncertain", False)
                            or item.get("verification_status") in {"needs_review", "insufficient_evidence"}
                        ),
                    )
                )
            except ValidationError as exc:
                raise InvalidLLMResponseError(
                    f"Agent '{self.agent_name}' finding #{idx} failed validation: {exc}"
                ) from exc

        heuristics: list[HeuristicEvaluationItem] = []
        raw_heuristics = raw.get("heuristic_evaluations")
        if isinstance(raw_heuristics, list):
            for idx, h_item in enumerate(raw_heuristics, start=1):
                if not isinstance(h_item, dict):
                    continue
                try:
                    heuristics.append(
                        HeuristicEvaluationItem(
                            heuristic_number=int(h_item.get("heuristic_number") or idx),
                            heuristic_name=str(h_item.get("heuristic_name") or f"Heuristic {idx}"),
                            evaluation=str(h_item.get("evaluation") or ""),
                            detected_issue=h_item.get("detected_issue"),
                            severity=_normalize_severity(h_item.get("severity") or "info"),
                            recommendation=h_item.get("recommendation"),
                            uncertain=bool(h_item.get("uncertain", False)),
                        )
                    )
                except ValidationError as exc:
                    raise InvalidLLMResponseError(
                        f"Heuristic evaluation item #{idx} failed validation: {exc}"
                    ) from exc

        limitations = [str(x) for x in (raw.get("limitations") or []) if x]
        if not vision_used and self.requires_screenshot_context:
            note = (
                f"Model '{model_used}' is text-only; visual attributes unverified by image "
                "inspection are based on OCR/metadata only."
            )
            if not any("text-only" in item.lower() or "vision" in item.lower() for item in limitations):
                limitations.append(note)

        raw_status = str(raw.get("status") or "success").lower()
        status_val = raw_status if raw_status in {"success", "partial", "error"} else "success"
        summary = str(raw.get("summary") or f"{self.agent_name} analysis completed.").strip()

        return SpecialistAgentResult(
            agent_name=self.agent_name,
            status=status_val,  # type: ignore[arg-type]
            summary=summary,
            findings=findings,
            heuristic_evaluations=heuristics,
            limitations=limitations,
            execution_metadata=ExecutionMetadata(
                model=model_used,
                execution_time=execution_time,
                vision_used=vision_used,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            ),
        )
