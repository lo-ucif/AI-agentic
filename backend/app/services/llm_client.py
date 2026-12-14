"""OpenAI-compatible LLM client with unified configuration and error handling."""

from collections.abc import Sequence
from dataclasses import dataclass
import logging
import time
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)

from app.core.config import DEFAULT_PROVIDER_BASE_URLS, Settings, get_settings
from app.core.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMInvalidModelError,
    LLMJSONValidationError,
    LLMProviderError,
    LLMQuotaExceededError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTimeoutError,
    sanitize_error_message,
)
from app.schemas.agent_outputs import is_reasoning_model

from app.services.agent_credentials import (
    AgentCredentialConfig,
    AgentCredentialManager,
    compute_key_fingerprint,
)
from app.services.rate_limit_manager import RateLimitManager

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class LLMCompletionResult:
    """Normalized completion payload returned by LLMClient."""

    model: str
    content: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None


def _extract_retry_after(exc: APIStatusError) -> float | None:
    """Extract Retry-After header in seconds when provided by the upstream API."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _extract_usage(response: Any) -> tuple[int | None, int | None]:
    """Safely extract input/output token counts when provider metadata is available."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return None, None

    input_tokens = getattr(usage, "prompt_tokens", None)
    if input_tokens is None:
        input_tokens = getattr(usage, "input_tokens", None)

    output_tokens = getattr(usage, "completion_tokens", None)
    if output_tokens is None:
        output_tokens = getattr(usage, "output_tokens", None)

    return input_tokens, output_tokens


def _extract_json_validation_details(
    exc: APIStatusError,
    api_key: str,
) -> tuple[bool, str, str | None]:
    """Inspect provider 400 body for json_validate_failed and sanitized failed_generation."""
    err_code = "json_validate_failed"
    failed_gen: str | None = None
    body: dict[str, Any] = {}
    response = getattr(exc, "response", None)
    if response is not None:
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

    err_obj = body.get("error") if isinstance(body.get("error"), dict) else {}
    raw_code = str(err_obj.get("code") or "").strip().lower()
    raw_msg = str(err_obj.get("message") or str(exc))
    raw_failed = err_obj.get("failed_generation")
    if isinstance(raw_failed, str) and raw_failed.strip():
        failed_gen = sanitize_error_message(raw_failed.strip(), api_key)

    lowered = raw_msg.lower()
    is_json_err = (
        raw_code in {"json_validate_failed", "invalid_json_output"}
        or "failed to validate json" in lowered
        or "failed to generate json" in lowered
        or "response_format" in lowered
        or "json_schema" in lowered
        or "json_object" in lowered
        or failed_gen is not None
    )
    if raw_code:
        err_code = raw_code
    return is_json_err, err_code, failed_gen


def _extract_quota_error_details(
    exc: APIStatusError,
    api_key: str,
) -> tuple[bool, str, str]:
    """Detect provider account-balance or quota-exhausted 403 errors (e.g. TokenRouter insufficient_user_quota)."""
    body: dict[str, Any] = {}
    response = getattr(exc, "response", None)
    if response is not None:
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

    err_obj = body.get("error") if isinstance(body.get("error"), dict) else {}
    raw_code = str(err_obj.get("code") or "").strip().lower()
    raw_msg = str(body.get("message") or err_obj.get("message") or str(exc))
    safe_msg = sanitize_error_message(raw_msg, api_key)
    lowered = safe_msg.lower()

    is_quota = (
        raw_code
        in {
            "insufficient_user_quota",
            "insufficient_quota",
            "insufficient_balance_error",
            "quota_exceeded",
        }
        or "insufficient_user_quota" in lowered
        or "insufficient_balance" in lowered
        or "insufficient balance" in lowered
        or "account quota is running low" in lowered
        or "recharge" in lowered
        or "insufficient quota" in lowered
    )
    return is_quota, (raw_code or "insufficient_user_quota"), safe_msg


def _looks_like_too_large(message: str) -> bool:
    """Detect oversized-request or context-length errors across providers."""
    lowered = message.lower()
    markers = (
        "request too large",
        "payload too large",
        "context_length_exceeded",
        "maximum context length",
        "too many tokens",
        "entity too large",
    )
    return any(marker in lowered for marker in markers)


def _looks_like_invalid_model(message: str) -> bool:
    """Detect invalid or unknown model errors across providers."""
    lowered = message.lower()
    markers = (
        "model_not_found",
        "invalid model",
        "model not found",
        "does not exist",
        "unknown model",
        "decommissioned",
        "model is unavailable",
        "model not available",
        "unsupported model",
    )
    return any(marker in lowered for marker in markers)


def _looks_like_auth_error(message: str) -> bool:
    """Detect authentication or invalid API key errors even when returned as 400."""
    lowered = message.lower()
    return any(
        marker in lowered
        for marker in ("invalid api key", "incorrect api key", "invalid_api_key", "unauthorized")
    )


class LLMClient:
    """Reusable OpenAI-compatible client with optional per-agent credential & queue isolation."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: OpenAI | None = None,
        *,
        agent_name: str | None = None,
        credential: AgentCredentialConfig | None = None,
        rate_limit_manager: RateLimitManager | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._agent_name = agent_name
        self._rate_limit_manager = rate_limit_manager

        if credential is not None:
            self._credential: AgentCredentialConfig | None = credential
        elif agent_name is not None:
            self._credential = AgentCredentialManager(self._settings).get_agent_config(agent_name)
        else:
            self._credential = None

        if self._credential is not None:
            self._api_key = self._credential.get_api_key()
            self._provider = self._credential.provider
            self._base_url = self._credential.base_url or DEFAULT_PROVIDER_BASE_URLS.get(
                self._provider.strip().lower(), ""
            )
            self._default_model = self._credential.model
            self._default_max_tokens = self._credential.max_output_tokens
            self._max_concurrent = self._credential.max_concurrent_requests
            self._key_fingerprint = self._credential.key_fingerprint
        else:
            self._api_key = self._settings.get_llm_api_key()
            self._provider = self._settings.llm_provider
            self._base_url = self._settings.resolve_llm_base_url()
            self._default_model = self._settings.llm_model
            self._default_max_tokens = self._settings.llm_max_tokens
            self._max_concurrent = self._settings.llm_max_concurrent_per_key
            self._key_fingerprint = compute_key_fingerprint(self._api_key)

        if client is not None:
            self._client = client
        else:
            if self._credential is not None:
                if not self._credential.is_configured():
                    raise LLMConfigurationError(
                        f"Missing required LLM credentials for agent '{self._credential.agent_name}'."
                    )
            else:
                self._settings.validate_llm_config()
            self._client = OpenAI(
                api_key=self._api_key,
                base_url=self._base_url or None,
                timeout=self._settings.llm_timeout,
                max_retries=0,
            )

    @property
    def provider(self) -> str:
        """Configured LLM provider identifier."""
        return self._provider

    @property
    def base_url(self) -> str:
        """Configured OpenAI-compatible base URL."""
        return self._base_url

    @property
    def default_model(self) -> str:
        """Default configured model name."""
        return self._default_model

    @property
    def key_fingerprint(self) -> str:
        """Non-reversible key fingerprint for queue isolation diagnostics."""
        return self._key_fingerprint

    def chat_completion(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float | None = None,
        response_format: dict[str, Any] | None = None,
        reasoning_effort: str | None = None,
    ) -> LLMCompletionResult:
        """Send a chat completion request and return normalized text and metadata."""
        if not messages:
            raise LLMConfigurationError("At least one message is required for an LLM request.")

        target_model = (model or self._default_model).strip()
        if not target_model:
            raise LLMConfigurationError("LLM model name is not configured.")

        target_temperature = (
            self._settings.llm_temperature if temperature is None else temperature
        )
        target_max_tokens = self._default_max_tokens if max_tokens is None else max_tokens
        target_timeout = self._settings.llm_timeout if timeout is None else timeout

        logger.info(
            "Sending LLM request agent=%s provider=%s model=%s messages=%d max_tokens=%d timeout=%.1fs",
            self._agent_name or "shared",
            self._provider or "unknown",
            target_model,
            len(messages),
            target_max_tokens,
            target_timeout,
        )

        started_at = time.perf_counter()
        create_kwargs: dict[str, Any] = {
            "model": target_model,
            "messages": list(messages),
            "temperature": target_temperature,
            "max_tokens": target_max_tokens,
            "timeout": target_timeout,
        }
        if response_format is not None:
            create_kwargs["response_format"] = response_format
        if reasoning_effort is not None and is_reasoning_model(target_model):
            create_kwargs["reasoning_effort"] = reasoning_effort

        def _invoke_once() -> Any:
            try:
                return self._client.chat.completions.create(**create_kwargs)
            except AuthenticationError as exc:
                logger.warning("LLM authentication failed for provider=%s", self._provider)
                raise LLMAuthenticationError(
                    "Authentication failed with the configured LLM provider. "
                    "Please verify your API key and account permissions."
                ) from exc
            except PermissionDeniedError as exc:
                is_quota, err_code, safe_detail = _extract_quota_error_details(exc, self._api_key)
                if is_quota:
                    logger.warning(
                        "LLM account quota exhausted provider=%s code=%s",
                        self._provider,
                        err_code,
                    )
                    raise LLMQuotaExceededError(
                        f"Provider account quota exhausted ({err_code}): {safe_detail}",
                        status_code=403,
                        error_code=err_code,
                    ) from exc
                logger.warning("LLM permission denied for provider=%s", self._provider)
                raise LLMAuthenticationError(
                    "Permission denied by the configured LLM provider. "
                    "Please verify your API key and account permissions."
                ) from exc
            except RateLimitError as exc:
                retry_after = _extract_retry_after(exc)
                wait_hint = (
                    f" Please wait {retry_after:g} seconds before retrying or check your quota."
                    if retry_after is not None
                    else " Please wait before retrying or check your provider quota."
                )
                logger.warning(
                    "LLM rate limit hit provider=%s model=%s retry_after=%s",
                    self._provider,
                    target_model,
                    retry_after,
                )
                raise LLMRateLimitError(
                    f"LLM rate limit exceeded (429).{wait_hint}",
                    retry_after=retry_after,
                ) from exc
            except APITimeoutError as exc:
                logger.warning(
                    "LLM request timed out provider=%s model=%s timeout=%.1fs",
                    self._provider,
                    target_model,
                    target_timeout,
                )
                raise LLMTimeoutError(
                    f"The LLM request timed out after {target_timeout:g} seconds."
                ) from exc
            except APIConnectionError as exc:
                logger.warning("LLM connection failed provider=%s", self._provider)
                raise LLMConnectionError(
                    "Unable to connect to the configured LLM provider. Check your network and LLM_BASE_URL."
                ) from exc
            except NotFoundError as exc:
                safe_msg = sanitize_error_message(str(exc), self._api_key)
                if _looks_like_invalid_model(safe_msg) or "model" in safe_msg.lower():
                    raise LLMInvalidModelError(
                        f"Model '{target_model}' was not found or is unavailable on the provider."
                    ) from exc
                raise LLMProviderError(
                    f"Requested resource was not found on the LLM provider: {safe_msg}"
                ) from exc
            except BadRequestError as exc:
                safe_msg = sanitize_error_message(str(exc), self._api_key)
                if _looks_like_auth_error(safe_msg):
                    raise LLMAuthenticationError(
                        "Authentication failed with the configured LLM provider. Please verify your API key."
                    ) from exc
                if _looks_like_too_large(safe_msg):
                    raise LLMRequestTooLargeError(
                        "The request is too large for the configured model or provider. "
                        "Please reduce the input size and try again."
                    ) from exc
                if _looks_like_invalid_model(safe_msg):
                    raise LLMInvalidModelError(
                        f"Model '{target_model}' is invalid or unsupported by the provider."
                    ) from exc
                is_json_err, err_code, failed_gen = _extract_json_validation_details(exc, self._api_key)
                if is_json_err:
                    preview = (failed_gen or "")[:240]
                    logger.warning(
                        "Provider JSON validation failed: agent=%s model=%s code=%s failed_gen_preview=%r",
                        self._agent_name or "shared",
                        target_model,
                        err_code,
                        preview,
                    )
                    raise LLMJSONValidationError(
                        f"LLM provider rejected structured JSON ({err_code}): {safe_msg}",
                        status_code=400,
                        error_code=err_code,
                        agent_name=self._agent_name,
                        failed_generation=failed_gen,
                    ) from exc
                raise LLMProviderError(f"LLM provider rejected the request: {safe_msg}") from exc
            except APIStatusError as exc:
                safe_msg = sanitize_error_message(str(exc), self._api_key)
                status_code = getattr(exc, "status_code", 502)
                if status_code == 413 or _looks_like_too_large(safe_msg):
                    raise LLMRequestTooLargeError(
                        "The request exceeds the maximum allowed size (413). "
                        "Please reduce the input size and try again."
                    ) from exc
                if status_code == 429:
                    retry_after = _extract_retry_after(exc)
                    raise LLMRateLimitError(
                        "LLM rate limit exceeded (429). Please wait before retrying or check your quota.",
                        retry_after=retry_after,
                    ) from exc
                if status_code in (402, 403):
                    is_quota, err_code, safe_detail = _extract_quota_error_details(
                        exc, self._api_key
                    )
                    if is_quota or status_code == 402:
                        raise LLMQuotaExceededError(
                            f"Provider account quota/balance exhausted ({err_code}): {safe_detail}",
                            status_code=status_code,
                            error_code=err_code,
                        ) from exc
                    raise LLMAuthenticationError(
                        "Permission denied by the configured LLM provider."
                    ) from exc
                if status_code == 401:
                    raise LLMAuthenticationError(
                        "Authentication failed with the configured LLM provider."
                    ) from exc
                if status_code == 404 or _looks_like_invalid_model(safe_msg):
                    raise LLMInvalidModelError(
                        f"Model '{target_model}' is invalid or unavailable."
                    ) from exc
                raise LLMProviderError(
                    f"LLM provider returned status {status_code}: {safe_msg}"
                ) from exc

        if self._rate_limit_manager is not None:
            response = self._rate_limit_manager.execute(
                self._agent_name or "shared",
                self._key_fingerprint,
                _invoke_once,
                max_concurrent=self._max_concurrent,
            )
        else:
            response = _invoke_once()

        choices = getattr(response, "choices", None)
        if not choices:
            raise LLMEmptyResponseError("The LLM provider returned no completion choices.")

        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            raise LLMEmptyResponseError("The LLM provider returned an empty response body.")

        input_tokens, output_tokens = _extract_usage(response)
        response_model = getattr(response, "model", None) or target_model
        finish_reason = getattr(choices[0], "finish_reason", None)
        elapsed_ms = (time.perf_counter() - started_at) * 1000.0

        logger.info(
            "LLM response received model=%s elapsed_ms=%.1f input_tokens=%s output_tokens=%s finish_reason=%s",
            response_model,
            elapsed_ms,
            input_tokens,
            output_tokens,
            finish_reason,
        )

        return LLMCompletionResult(
            model=response_model,
            content=content.strip(),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason=str(finish_reason) if finish_reason is not None else None,
        )
