"""Custom exceptions and safe error utilities for LLM integration."""

import re

_SECRET_PATTERN = re.compile(r"\b(?:sk|gsk|pk)-[A-Za-z0-9_-]{8,}\b")


def sanitize_error_message(message: str, secret: str | None = None) -> str:
    """Remove potential API keys from error messages before logging or returning."""
    sanitized = _SECRET_PATTERN.sub("[REDACTED]", message)
    if secret:
        sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


class LLMError(Exception):
    """Base exception for all LLM client and service errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: str = "llm_error",
        retry_after: float | None = None,
    ) -> None:
        super().__init__(sanitize_error_message(message))
        self.message = sanitize_error_message(message)
        self.status_code = status_code
        self.error_code = error_code
        self.retry_after = retry_after


class LLMConfigurationError(LLMError):
    """Raised when required LLM configuration is missing or invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            status_code=500,
            error_code="configuration_error",
        )


class LLMAuthenticationError(LLMError):
    """Raised when provider authentication or API key validation fails."""

    def __init__(self, message: str = "Authentication failed with the LLM provider.") -> None:
        super().__init__(
            message,
            status_code=401,
            error_code="authentication_error",
        )


class LLMRateLimitError(LLMError):
    """Raised when the LLM provider rejects a request due to rate limiting (429)."""

    def __init__(
        self,
        message: str = "LLM rate limit exceeded. Please wait before retrying or check your quota.",
        *,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=429,
            error_code="rate_limit_error",
            retry_after=retry_after,
        )


class LLMRequestTooLargeError(LLMError):
    """Raised when the request exceeds the provider payload or context limit (413)."""

    def __init__(
        self,
        message: str = (
            "The request is too large for the configured model or provider. "
            "Please reduce the input size and try again."
        ),
    ) -> None:
        super().__init__(
            message,
            status_code=413,
            error_code="request_too_large",
        )


class LLMConnectionError(LLMError):
    """Raised when connecting to the LLM provider fails."""

    def __init__(self, message: str = "Unable to connect to the LLM provider.") -> None:
        super().__init__(
            message,
            status_code=503,
            error_code="connection_error",
        )


class LLMTimeoutError(LLMError):
    """Raised when an LLM request exceeds the configured timeout."""

    def __init__(self, message: str = "The LLM request timed out.") -> None:
        super().__init__(
            message,
            status_code=504,
            error_code="timeout_error",
        )


class LLMInvalidModelError(LLMError):
    """Raised when the configured or requested model is invalid or unsupported."""

    def __init__(self, message: str = "The specified LLM model is invalid or unavailable.") -> None:
        super().__init__(
            message,
            status_code=400,
            error_code="invalid_model",
        )


class LLMProviderError(LLMError):
    """Raised for unexpected upstream LLM provider errors."""

    def __init__(self, message: str = "The LLM provider returned an unexpected error.") -> None:
        super().__init__(
            message,
            status_code=502,
            error_code="provider_error",
        )


class LLMEmptyResponseError(LLMError):
    """Raised when the LLM provider returns an empty or missing text response."""

    def __init__(self, message: str = "The LLM provider returned an empty response.") -> None:
        super().__init__(
            message,
            status_code=502,
            error_code="empty_response",
        )
