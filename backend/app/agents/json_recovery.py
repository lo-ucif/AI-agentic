"""Controlled JSON validation and safe recovery loop for AI agents."""

import inspect
import logging
from typing import Any

from app.core.exceptions import (
    InvalidLLMResponseError,
    LLMJSONValidationError,
    LLMProviderError,
    LLMRequestTooLargeError,
)
from app.schemas.agent_outputs import (
    build_response_format,
    is_reasoning_model,
    parse_json_object_strict,
    validate_agent_json_payload,
)
from app.services.rate_limit_manager import RateLimitManager

logger = logging.getLogger(__name__)


def _supports_kwarg(fn: Any, name: str) -> bool:
    """Return True if callable accepts the named keyword argument or **kwargs."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD or param.name == name:
            return True
    return False


def _is_json_provider_rejection(exc: LLMProviderError) -> bool:
    """Detect provider HTTP 400 structured-JSON or response_format rejections."""
    if isinstance(exc, LLMJSONValidationError):
        return True
    lowered = exc.message.lower()
    return any(
        marker in lowered
        for marker in (
            "failed to validate json",
            "failed to generate json",
            "json_validate_failed",
            "response_format",
            "json_object",
            "json_schema",
        )
    )


def _try_validate_raw_text(agent_name: str, raw_text: str) -> dict[str, Any]:
    """Parse strict JSON object and validate required fields, types, enums, and nested items."""
    parsed = parse_json_object_strict(raw_text, agent_name=agent_name)
    return validate_agent_json_payload(agent_name, parsed, strict_severity=False)


def _build_repair_messages(
    base_messages: list[dict[str, Any]],
    *,
    agent_name: str,
    error_reason: str,
) -> list[dict[str, Any]]:
    """Build corrected prompt messages instructing concise schema-valid JSON without fences."""
    repair_note = (
        f"CORRECTION REQUIRED for agent '{agent_name}': Your previous output failed JSON/schema "
        f"validation ({error_reason}). Return ONLY one complete, concise, valid JSON object matching "
        "the required schema. Do NOT include Markdown fences (```json), comments, trailing commas, "
        "or any text outside the JSON object. Keep strings concise so the JSON finishes cleanly."
    )
    return [*base_messages, {"role": "user", "content": repair_note}]


def invoke_agent_with_json_recovery(
    *,
    agent_name: str,
    client: Any,
    messages: list[dict[str, Any]],
    model: str | None,
    target_model: str,
    provider: str,
    max_tokens: int,
    rate_limit_manager: RateLimitManager | None = None,
    cache_digest: str | None = None,
    key_fingerprint: str = "unconfigured",
    max_repair_retries: int = 2,
) -> tuple[Any, dict[str, Any]]:
    """Call LLM with provider-compatible JSON mode, strict validation, and bounded safe recovery."""
    if rate_limit_manager is not None and cache_digest is not None:
        cached = rate_limit_manager.lookup_cache(
            agent_name, target_model or client.default_model, cache_digest
        )
        if cached is not None:
            validated_cached = _try_validate_raw_text(agent_name, cached.content)
            return cached, validated_cached

    supports_reasoning_kwarg = _supports_kwarg(client.chat_completion, "reasoning_effort")
    reasoning_effort = "low" if (supports_reasoning_kwarg and is_reasoning_model(target_model)) else None
    current_max_tokens = max(256, int(max_tokens))

    # Determine initial provider-compatible format
    fmt_mode: str = "auto"
    current_messages = list(messages)
    last_validation_err: InvalidLLMResponseError | None = None
    last_provider_err: LLMProviderError | None = None
    last_raw_content: str | None = None

    for attempt in range(max_repair_retries + 1):
        resp_fmt = build_response_format(
            provider,
            target_model,
            agent_name,
            mode=fmt_mode,  # type: ignore[arg-type]
        )
        call_kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": current_max_tokens,
        }
        if resp_fmt is not None:
            call_kwargs["response_format"] = resp_fmt
        if reasoning_effort is not None:
            call_kwargs["reasoning_effort"] = reasoning_effort

        try:
            completion = client.chat_completion(current_messages, **call_kwargs)
        except LLMRequestTooLargeError:
            raise
        except LLMProviderError as exc:
            if not _is_json_provider_rejection(exc):
                raise
            last_provider_err = exc
            failed_gen = getattr(exc, "failed_generation", None)
            logger.warning(
                "JSON provider validation rejection: agent=%s model=%s attempt=%d/%d code=%s",
                agent_name,
                target_model,
                attempt + 1,
                max_repair_retries + 1,
                getattr(exc, "error_code", "provider_error"),
            )

            # Only accept failed_generation if it is syntactically complete & strictly schema-valid
            if failed_gen:
                try:
                    validated = _try_validate_raw_text(agent_name, failed_gen)
                    logger.info(
                        "Recovered strictly valid JSON object from sanitized failed_generation: agent=%s",
                        agent_name,
                    )
                    synthesized = type(
                        "_RecoveredCompletion",
                        (),
                        {
                            "model": target_model,
                            "content": failed_gen,
                            "input_tokens": None,
                            "output_tokens": None,
                        },
                    )()
                    return synthesized, validated
                except InvalidLLMResponseError as parse_err:
                    reason = parse_err.message
            else:
                reason = exc.message

            if attempt >= max_repair_retries:
                raise

            if rate_limit_manager is not None:
                rate_limit_manager.record_retry(agent_name, reason="json_validation_recovery")

            # Escalate output token budget (avoid reasoning/JSON truncation) & relax format step-by-step
            current_max_tokens = min(max(current_max_tokens * 2, 2400), 4096)
            if resp_fmt and resp_fmt.get("type") == "json_schema":
                fmt_mode = "json_object"
            else:
                fmt_mode = "text"
            current_messages = _build_repair_messages(
                messages, agent_name=agent_name, error_reason=reason
            )
            continue

        try:
            validated = _try_validate_raw_text(agent_name, completion.content)
            if rate_limit_manager is not None and cache_digest is not None:
                rate_limit_manager.store_cache(
                    agent_name,
                    target_model or getattr(client, "default_model", target_model),
                    cache_digest,
                    completion,
                )
            return completion, validated
        except InvalidLLMResponseError as exc:
            last_validation_err = exc
            finish_reason = getattr(completion, "finish_reason", None)
            logger.warning(
                "Agent JSON schema validation failed: agent=%s model=%s attempt=%d/%d finish_reason=%s err=%s",
                agent_name,
                completion.model,
                attempt + 1,
                max_repair_retries + 1,
                finish_reason,
                exc.message,
            )
            if completion.content == last_raw_content and current_max_tokens >= 2400:
                raise
            last_raw_content = completion.content
            if attempt >= max_repair_retries:
                raise

            if rate_limit_manager is not None:
                rate_limit_manager.record_retry(agent_name, reason="invalid_json_schema_retry")

            if finish_reason == "length" or current_max_tokens < 2400:
                current_max_tokens = min(max(current_max_tokens * 2, 2400), 4096)
            if fmt_mode == "auto" and resp_fmt and resp_fmt.get("type") == "json_schema":
                fmt_mode = "json_object"
            current_messages = _build_repair_messages(
                messages, agent_name=agent_name, error_reason=exc.message
            )

    if last_validation_err is not None:
        raise last_validation_err
    if last_provider_err is not None:
        raise last_provider_err
    raise InvalidLLMResponseError(f"Agent '{agent_name}' failed to produce validated JSON.")
