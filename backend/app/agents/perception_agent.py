"""Interface Perception Agent implementation (Phase 06)."""

import base64
import hashlib
import json
import logging
from pathlib import Path
import time
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    InvalidLLMResponseError,
    LLMError,
    LLMProviderError,
    LLMRequestTooLargeError,
    VisionNotSupportedError,
)
from app.prompts import load_system_prompt
from app.schemas.perception import (
    COMPONENT_TYPES,
    ComponentType,
    DetectedComponent,
    InterfaceRegion,
    PerceptionBoundingBox,
    PerceptionFinding,
    PerceptionInput,
    PerceptionObservation,
    PerceptionResult,
)
from app.services.agent_credentials import AgentCredentialConfig, AgentCredentialManager
from app.services.context_controller import AgentContextController
from app.services.llm_client import LLMClient
from app.services.rate_limit_manager import RateLimitManager
from app.vision.image_validator import FORMAT_TO_MEDIA_TYPE, normalize_format_name

logger = logging.getLogger(__name__)

_VISION_MODEL_PATTERNS: tuple[str, ...] = (
    "gpt-4o",
    "gpt-4.1",
    "gpt-4-turbo",
    "gpt-4-vision",
    "o1",
    "o3",
    "o4-mini",
    "claude-3",
    "claude-sonnet-4",
    "claude-opus-4",
    "gemini-1.5",
    "gemini-2",
    "gemini-3",
    "gemini-4",
    "llama-3.2-11b-vision",
    "llama-3.2-90b-vision",
    "llama-4-scout",
    "llama-4-maverick",
    "qwen2.5-vl",
    "qwen2-vl",
    "pixtral",
    "llava",
)

_COMPONENT_TYPE_ALIASES: dict[str, ComponentType] = {
    "text_field": "input",
    "textfield": "input",
    "textbox": "input",
    "text_input": "input",
    "field": "input",
    "link": "navigation",
    "nav": "navigation",
    "navbar": "navigation",
    "menu": "navigation",
    "header": "container",
    "footer": "container",
    "section": "container",
    "panel": "container",
    "title": "heading",
    "text": "paragraph",
    "checkbox_input": "checkbox",
    "radio": "radio_button",
    "select": "dropdown",
    "img": "image",
    "dialog": "modal",
}


def model_supports_vision(model_name: str | None, settings: Settings | None = None) -> bool:
    """Conservatively check whether the configured/selected LLM model supports vision inputs."""
    cfg = settings or get_settings()
    target = (model_name or cfg.llm_model or "").strip()

    if cfg.llm_supports_vision is not None and (
        model_name is None or target == cfg.llm_model.strip()
    ):
        return cfg.llm_supports_vision

    lowered = target.lower()
    if not lowered:
        return False

    # Text-only OSS models must never be misclassified as vision models.
    if "gpt-oss" in lowered or "whisper" in lowered or "guard" in lowered:
        return False

    return any(pattern in lowered for pattern in _VISION_MODEL_PATTERNS)


def _normalize_component_type(raw_type: Any) -> ComponentType:
    """Map LLM component type labels to the strict ComponentType enum."""
    if not isinstance(raw_type, str):
        return "other"
    cleaned = raw_type.strip().lower().replace(" ", "_").replace("-", "_")
    if cleaned in COMPONENT_TYPES:
        return cleaned  # type: ignore[return-value]
    return _COMPONENT_TYPE_ALIASES.get(cleaned, "other")


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Safely extract and parse a JSON object from raw LLM response text."""
    if not raw_text or not raw_text.strip():
        raise InvalidLLMResponseError("LLM returned an empty response when JSON was expected.")

    text = raw_text.strip()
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
            raise InvalidLLMResponseError("LLM response did not contain a valid JSON object.")
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise InvalidLLMResponseError("Failed to parse JSON from LLM response.") from exc

    if not isinstance(parsed, dict):
        raise InvalidLLMResponseError("LLM response JSON must be an object.")
    return parsed


def _parse_bounded_box(
    raw_box: Any,
    *,
    image_width: int,
    image_height: int,
    context_label: str,
    uncertainties: list[dict[str, Any] | str],
) -> PerceptionBoundingBox | None:
    """Validate a bounding box dict against non-negative and image-boundary rules."""
    if raw_box is None:
        return None
    if not isinstance(raw_box, dict):
        uncertainties.append(f"Omitted non-object bounding box for {context_label}.")
        return None

    try:
        box = PerceptionBoundingBox.model_validate(raw_box)
    except ValidationError:
        uncertainties.append(
            f"Omitted invalid bounding box coordinates for {context_label} (must be non-negative with positive size)."
        )
        return None

    if not box.fits_within(image_width, image_height):
        uncertainties.append(
            f"Omitted out-of-bounds bounding box for {context_label} exceeding {image_width}x{image_height}."
        )
        return None

    return box


def _parse_confidence(raw_conf: Any, *, context_label: str) -> float:
    """Validate numeric confidence in [0.0, 1.0]."""
    if raw_conf is None:
        return 0.5
    try:
        val = float(raw_conf)
    except (TypeError, ValueError) as exc:
        raise InvalidLLMResponseError(
            f"Invalid non-numeric confidence for {context_label}."
        ) from exc

    if not 0.0 <= val <= 1.0:
        raise InvalidLLMResponseError(
            f"Confidence value {val} for {context_label} is outside [0.0, 1.0]."
        )
    return round(val, 4)


def validate_perception_bounds(result: PerceptionResult, image_width: int, image_height: int) -> None:
    """Validate all bounding boxes in a PerceptionResult fit within original screenshot dimensions."""
    for region in result.interface_regions:
        if region.bounding_box is not None and not region.bounding_box.fits_within(
            image_width, image_height
        ):
            raise InvalidLLMResponseError(
                f"Interface region '{region.name}' bounding box exceeds image bounds."
            )
    for comp in result.components:
        if comp.bounding_box is not None and not comp.bounding_box.fits_within(
            image_width, image_height
        ):
            raise InvalidLLMResponseError(
                f"Component '{comp.id}' bounding box exceeds image bounds."
            )


def build_perception_user_prompt(
    perception_input: PerceptionInput,
    *,
    vision_enabled: bool,
    context_controller: AgentContextController | None = None,
    token_budget: int | None = None,
    shrink_level: int = 0,
) -> str:
    """Construct compact, optimized structured user context via AgentContextController."""
    orig_w = perception_input.image_dimensions.width
    orig_h = perception_input.image_dimensions.height
    ocr = perception_input.ocr
    ocr_w = ocr.image_dimensions.width
    ocr_h = ocr.image_dimensions.height

    scale_x = orig_w / ocr_w if ocr_w else 1.0
    scale_y = orig_h / ocr_h if ocr_h else 1.0
    scaled_ocr_dict = ocr.model_dump()
    scaled_elements = []
    for el in ocr.detected_elements:
        bx = el.bounding_box
        scaled_elements.append(
            {
                "text": el.text,
                "confidence": el.confidence,
                "bounding_box": {
                    "x": int(round(bx.x * scale_x)),
                    "y": int(round(bx.y * scale_y)),
                    "width": max(1, int(round(bx.width * scale_x))),
                    "height": max(1, int(round(bx.height * scale_y))),
                },
            }
        )
    scaled_ocr_dict["detected_elements"] = scaled_elements

    controller = context_controller or AgentContextController()
    controlled = controller.build_context(
        "perception",
        image_id=perception_input.image_id,
        image_dimensions={"width": orig_w, "height": orig_h},
        image_format=perception_input.image_format,
        quality=perception_input.quality,
        ocr=scaled_ocr_dict,
        vision_enabled=vision_enabled,
        token_budget=token_budget,
        shrink_level=shrink_level,
    )

    mode_instruction = (
        "Both the screenshot image and OCR/metadata are attached. Combine visual and OCR evidence."
        if vision_enabled
        else (
            "NO screenshot image is attached because the active model is text-only. "
            "Catalog all OCR-detected text elements as components (use 'label', 'heading', "
            "'paragraph', or 'other' with verification_status='needs_review' when visual "
            "interactivity cannot be confirmed from OCR alone), clearly document this text-only "
            "limitation in 'limitations', and never invent unlabelled icons or purely visual elements."
        )
    )

    return (
        f"{mode_instruction}\n"
        f"Ensure all bounding boxes are non-negative integers within {orig_w}x{orig_h}.\n\n"
        f"INPUT_DATA:\n{controlled.serialized_json}"
    )


def _encode_image_data_url(image_path: Path, image_format: str | None) -> str:
    """Encode a screenshot file as a base64 data URI without logging image contents."""
    raw_bytes = image_path.read_bytes()
    fmt_norm = normalize_format_name(image_format or image_path.suffix.lstrip("."))
    media_type = FORMAT_TO_MEDIA_TYPE.get(fmt_norm, "image/png")
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{media_type};base64,{b64}"


class InterfacePerceptionAgent:
    """Agent 1: Analyzes screenshots/OCR/metadata using perception.txt and existing LLMClient."""

    agent_name: str = "perception"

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

    def run(
        self,
        perception_input: PerceptionInput,
        *,
        image_path: Path | None = None,
        use_vision: bool | None = None,
        model: str | None = None,
    ) -> PerceptionResult:
        """Execute Interface Perception analysis with isolated key, budgeted context, and 413 recovery."""
        started_at = time.perf_counter()
        target_model = (model or self._credential.model or self._settings.llm_model).strip()
        logger.info("Agent execution started: agent=%s image_id=%s", self.agent_name, perception_input.image_id)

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
            system_prompt = load_system_prompt(self.agent_name)
            logger.info("System Prompt loaded: agent=%s chars=%d", self.agent_name, len(system_prompt))

            vision_capable = model_supports_vision(target_model, self._settings)
            if use_vision is True and not vision_capable:
                raise VisionNotSupportedError(
                    f"Configured model '{target_model or 'unknown'}' does not support vision image inputs."
                )
            if use_vision is True and image_path is None:
                raise VisionNotSupportedError("Image file path is required when use_vision=True.")

            vision_enabled = (
                bool(use_vision)
                if use_vision is not None
                else (vision_capable and image_path is not None)
            )

            client = self._get_llm_client()
            completion = None
            last_413_exc: LLMRequestTooLargeError | None = None

            for shrink_level in (0, 1, 2):
                effective_vision = vision_enabled and shrink_level == 0
                user_prompt = build_perception_user_prompt(
                    perception_input,
                    vision_enabled=effective_vision,
                    context_controller=self._context_controller,
                    token_budget=self._credential.max_input_tokens,
                    shrink_level=shrink_level,
                )

                if effective_vision and image_path is not None:
                    data_url = _encode_image_data_url(image_path, perception_input.image_format)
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
                    "LLM request started: agent=%s model=%s vision_enabled=%s shrink_level=%d",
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
                        "HTTP 413 for perception; shrinking context (shrink_level=%d)",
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
                raise InvalidLLMResponseError("Perception agent received no completion.")

            logger.info(
                "LLM response received: agent=%s model=%s chars=%d",
                self.agent_name,
                completion.model,
                len(completion.content),
            )

            raw_json = _extract_json_payload(completion.content)
            elapsed_ms = int(round((time.perf_counter() - started_at) * 1000))

            if self._rate_limit_manager is not None:
                self._rate_limit_manager.record_completion_usage(
                    self.agent_name,
                    input_tokens=completion.input_tokens,
                    output_tokens=completion.output_tokens,
                    latency_ms=float(elapsed_ms),
                )
                self._rate_limit_manager.record_agent_status(self.agent_name, status="success")

            result = self._normalize_and_validate(
                raw_json,
                perception_input=perception_input,
                model_used=completion.model,
                vision_used=vision_enabled,
                processing_time_ms=max(0, elapsed_ms),
            )
            logger.info(
                "JSON validation completed: agent=%s components=%d regions=%d",
                self.agent_name,
                len(result.components),
                len(result.interface_regions),
            )
            logger.info(
                "Agent execution completed: agent=%s image_id=%s status=%s elapsed_ms=%d",
                self.agent_name,
                perception_input.image_id,
                result.status,
                result.processing_time_ms,
            )
            return result

        except LLMError as exc:
            if self._rate_limit_manager is not None:
                self._rate_limit_manager.record_agent_status(
                    self.agent_name, status="failed", error=exc.message
                )
            logger.warning(
                "Agent execution failed: agent=%s image_id=%s error_code=%s",
                self.agent_name,
                perception_input.image_id,
                exc.error_code,
            )
            raise
        except Exception as exc:
            if self._rate_limit_manager is not None:
                self._rate_limit_manager.record_agent_status(
                    self.agent_name, status="failed", error=str(exc)
                )
            logger.exception(
                "Agent execution failed unexpectedly: agent=%s image_id=%s",
                self.agent_name,
                perception_input.image_id,
            )
            raise

    def _normalize_and_validate(
        self,
        raw: dict[str, Any],
        *,
        perception_input: PerceptionInput,
        model_used: str,
        vision_used: bool,
        processing_time_ms: int,
    ) -> PerceptionResult:
        """Normalize LLM JSON (supporting both perception.txt and API schema keys) into PerceptionResult."""
        img_w = perception_input.image_dimensions.width
        img_h = perception_input.image_dimensions.height

        uncertainties: list[dict[str, Any] | str] = []
        raw_unc = raw.get("uncertainties")
        if raw_unc is None:
            raw_unc = raw.get("uncertain_observations")
        if isinstance(raw_unc, list):
            uncertainties.extend(raw_unc)

        raw_desc = raw.get("interface_description")
        platform_hint: str | None = None
        if isinstance(raw_desc, dict):
            platform_hint = raw_desc.get("platform_hint")
            parts = [
                p
                for p in (raw_desc.get("page_purpose"), raw_desc.get("overall_structure"))
                if isinstance(p, str) and p.strip()
            ]
            interface_description = (
                " — ".join(parts)
                if parts
                else (raw.get("summary") or "Interface perception completed.")
            )
        elif isinstance(raw_desc, str) and raw_desc.strip():
            interface_description = raw_desc.strip()
        else:
            interface_description = str(raw.get("summary") or "Interface perception completed.")

        raw_regions = raw.get("interface_regions")
        if raw_regions is None:
            raw_regions = raw.get("main_regions")
        regions: list[InterfaceRegion] = []
        if isinstance(raw_regions, list):
            for idx, reg in enumerate(raw_regions, start=1):
                if not isinstance(reg, dict):
                    continue
                reg_name = str(reg.get("name") or f"region_{idx}")
                reg_box = _parse_bounded_box(
                    reg.get("bounding_box"),
                    image_width=img_w,
                    image_height=img_h,
                    context_label=f"region '{reg_name}'",
                    uncertainties=uncertainties,
                )
                reg_conf = (
                    _parse_confidence(reg.get("confidence"), context_label=f"region '{reg_name}'")
                    if reg.get("confidence") is not None
                    else None
                )
                regions.append(
                    InterfaceRegion(
                        region_id=reg.get("region_id") or f"REGION-{idx:03d}",
                        name=reg_name,
                        description=str(reg.get("description") or ""),
                        bounding_box=reg_box,
                        confidence=reg_conf,
                    )
                )

        raw_components = raw.get("components")
        if raw_components is None:
            raw_components = raw.get("detected_components")
        components: list[DetectedComponent] = []
        if isinstance(raw_components, list):
            for idx, comp in enumerate(raw_components, start=1):
                if not isinstance(comp, dict):
                    continue
                comp_id = str(comp.get("id") or comp.get("component_id") or f"COMP-{idx:03d}")
                comp_type = _normalize_component_type(comp.get("type") or comp.get("component_type"))
                evidence = comp.get("evidence") if isinstance(comp.get("evidence"), dict) else {}

                raw_box = comp.get("bounding_box") or evidence.get("bounding_box")
                box = _parse_bounded_box(
                    raw_box,
                    image_width=img_w,
                    image_height=img_h,
                    context_label=f"component '{comp_id}'",
                    uncertainties=uncertainties,
                )
                conf = _parse_confidence(
                    comp.get("confidence"),
                    context_label=f"component '{comp_id}'",
                )
                evidence_source = str(
                    comp.get("evidence_source")
                    or evidence.get("source")
                    or ("vision_and_ocr" if vision_used else "ocr")
                )
                components.append(
                    DetectedComponent(
                        id=comp_id,
                        type=comp_type,
                        label=comp.get("label"),
                        visible_text=comp.get("visible_text"),
                        region=comp.get("region"),
                        bounding_box=box,
                        confidence=conf,
                        evidence_source=evidence_source,
                        evidence_description=evidence.get("description"),
                        verification_status=str(comp.get("verification_status") or "confirmed"),
                    )
                )

        observations: list[PerceptionObservation] = []
        if isinstance(raw.get("observations"), list):
            for obs in raw["observations"]:
                if isinstance(obs, str) and obs.strip():
                    observations.append(PerceptionObservation(description=obs.strip()))
                elif isinstance(obs, dict) and obs.get("description"):
                    obs_box = _parse_bounded_box(
                        obs.get("bounding_box"),
                        image_width=img_w,
                        image_height=img_h,
                        context_label="observation",
                        uncertainties=uncertainties,
                    )
                    observations.append(
                        PerceptionObservation(
                            description=str(obs["description"]),
                            evidence_source=obs.get("evidence_source") or obs.get("source"),
                            bounding_box=obs_box,
                            confidence=(
                                _parse_confidence(obs.get("confidence"), context_label="observation")
                                if obs.get("confidence") is not None
                                else None
                            ),
                        )
                    )

        findings: list[PerceptionFinding] = []
        if isinstance(raw.get("findings"), list):
            for idx, item in enumerate(raw["findings"], start=1):
                if isinstance(item, dict):
                    try:
                        findings.append(
                            PerceptionFinding(
                                id=str(item.get("id") or f"PERC-{idx:03d}"),
                                title=str(item.get("title") or "Perception observation"),
                                description=str(item.get("description") or ""),
                                affected_element=item.get("affected_element"),
                                severity=item.get("severity") or "informational",
                                confidence=_parse_confidence(
                                    item.get("confidence"), context_label=f"finding '{idx}'"
                                ),
                                verification_status=str(
                                    item.get("verification_status") or "needs_review"
                                ),
                            )
                        )
                    except ValidationError:
                        continue

        limitations = [str(item) for item in (raw.get("limitations") or []) if item]
        if not vision_used:
            limitation_msg = (
                f"Configured model '{model_used}' does not support vision image inputs; "
                "analysis was performed using OCR results and image metadata only."
            )
            if not any("vision" in item.lower() for item in limitations):
                limitations.append(limitation_msg)

        errors = [str(item) for item in (raw.get("errors") or []) if item]
        raw_status = str(raw.get("status") or "success").lower()
        status_val = raw_status if raw_status in {"success", "partial", "error"} else "success"

        try:
            result = PerceptionResult(
                agent_name="perception",
                status=status_val,  # type: ignore[arg-type]
                image_id=perception_input.image_id,
                model=model_used,
                vision_used=vision_used,
                platform_hint=platform_hint,
                interface_description=interface_description,
                interface_regions=regions,
                components=components,
                observations=observations,
                uncertainties=uncertainties,
                findings=findings,
                limitations=limitations,
                errors=errors,
                processing_time_ms=processing_time_ms,
            )
            validate_perception_bounds(result, img_w, img_h)
            return result
        except ValidationError as exc:
            raise InvalidLLMResponseError(
                f"Perception output failed Pydantic schema validation: {exc}"
            ) from exc
