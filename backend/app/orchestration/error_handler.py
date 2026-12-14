"""Structured, secret-safe error handling for LangGraph orchestration nodes."""

from datetime import datetime, timezone
from typing import Any

from app.core.exceptions import (
    AgentInputError,
    BrowserError,
    ImageProcessingError,
    InvalidLLMResponseError,
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTimeoutError,
    OCRError,
    ValidationPipelineError,
    sanitize_error_message,
)


def classify_exception(exc: Exception) -> tuple[str, int | None]:
    """Map an exception into a normalized orchestration error_code and optional status_code."""
    if isinstance(exc, LLMRateLimitError):
        return "rate_limit_error", 429
    if isinstance(exc, LLMRequestTooLargeError):
        return "request_too_large", 413
    if isinstance(exc, LLMAuthenticationError):
        return "authentication_error", 401
    if isinstance(exc, LLMConnectionError):
        return "connection_error", 503
    if isinstance(exc, LLMTimeoutError):
        return "timeout_error", 504
    if isinstance(exc, InvalidLLMResponseError):
        return "invalid_llm_response", 502
    if isinstance(exc, LLMEmptyResponseError):
        return "empty_llm_response", 502
    if isinstance(exc, LLMConfigurationError):
        return "configuration_error", 500
    if isinstance(exc, LLMError):
        return exc.error_code, exc.status_code
    if isinstance(exc, (ImageProcessingError, OCRError, AgentInputError, BrowserError, ValidationPipelineError)):
        return exc.error_code, exc.status_code
    return "agent_execution_error", 500


def build_error_record(
    agent_name: str,
    exc: Exception,
    *,
    stage: str = "execution",
    secret: str | None = None,
) -> dict[str, Any]:
    """Create a sanitized, serializable error entry without exposing API keys."""
    error_code, status_code = classify_exception(exc)
    raw_msg = getattr(exc, "message", None) or str(exc) or type(exc).__name__
    safe_message = sanitize_error_message(str(raw_msg), secret=secret)

    record: dict[str, Any] = {
        "agent": agent_name,
        "stage": stage,
        "error_code": error_code,
        "status_code": status_code,
        "message": safe_message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is not None:
        record["retry_after"] = retry_after
    return record


def handle_node_exception(
    agent_name: str,
    exc: Exception,
    *,
    result_key: str,
    stage: str = "execution",
    secret: str | None = None,
) -> dict[str, Any]:
    """Return a LangGraph state update recording node failure without crashing peers."""
    return {
        result_key: None,
        "agent_statuses": {agent_name: "failed"},
        "errors": [build_error_record(agent_name, exc, stage=stage, secret=secret)],
    }
