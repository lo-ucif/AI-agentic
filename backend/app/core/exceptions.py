"""Custom exceptions and safe error utilities for LLM and image processing."""

import re

_SECRET_PATTERN = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{8,}|gsk_[A-Za-z0-9_-]{8,}|pk_[A-Za-z0-9_-]{8,}|tr-[A-Za-z0-9_-]{8,}|trk_[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._-]{8,})\b"
)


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


class LLMQuotaExceededError(LLMError):
    """Raised when the provider account balance/quota is exhausted (e.g. HTTP 403 insufficient_user_quota)."""

    def __init__(
        self,
        message: str = (
            "LLM provider account quota is exhausted (insufficient_user_quota). "
            "Please check or recharge your provider account balance."
        ),
        *,
        status_code: int = 403,
        error_code: str = "insufficient_user_quota",
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            error_code=error_code,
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

    def __init__(
        self,
        message: str = "The LLM provider returned an unexpected error.",
        *,
        status_code: int = 502,
        error_code: str = "provider_error",
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            error_code=error_code,
        )


class LLMEmptyResponseError(LLMError):
    """Raised when the LLM provider returns an empty or missing text response."""

    def __init__(self, message: str = "The LLM provider returned an empty response.") -> None:
        super().__init__(
            message,
            status_code=502,
            error_code="empty_response",
        )


class InvalidLLMResponseError(LLMError):
    """Raised when the LLM returns malformed or schema-invalid JSON."""

    def __init__(self, message: str = "The LLM returned an invalid structured response.") -> None:
        super().__init__(
            message,
            status_code=502,
            error_code="INVALID_LLM_RESPONSE",
        )


class LLMJSONValidationError(LLMProviderError):
    """Raised when the LLM provider rejects structured JSON output (e.g. json_validate_failed)."""

    def __init__(
        self,
        message: str = "LLM provider failed to validate structured JSON output.",
        *,
        status_code: int = 400,
        error_code: str = "json_validate_failed",
        agent_name: str | None = None,
        failed_generation: str | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            error_code=error_code,
        )
        self.agent_name = agent_name
        self.failed_generation = (
            sanitize_error_message(failed_generation) if failed_generation else None
        )


class VisionNotSupportedError(LLMError):
    """Raised when image input is required but the configured model does not support vision."""

    def __init__(
        self,
        message: str = "The configured LLM model does not support image/vision inputs.",
    ) -> None:
        super().__init__(
            message,
            status_code=400,
            error_code="VISION_NOT_SUPPORTED",
        )


class ImageProcessingError(Exception):
    """Base exception for image upload, validation, loading, and preprocessing errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "image_processing_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class ImageValidationError(ImageProcessingError):
    """Raised when an uploaded image fails general validation checks."""

    def __init__(self, message: str = "Uploaded image is invalid.") -> None:
        super().__init__(message, status_code=400, error_code="image_validation_error")


class UnsupportedImageFormatError(ImageProcessingError):
    """Raised when an image extension or format is not supported."""

    def __init__(self, message: str = "Unsupported image format.") -> None:
        super().__init__(message, status_code=415, error_code="unsupported_image_format")


class ImageTooLargeError(ImageProcessingError):
    """Raised when an uploaded image exceeds the configured maximum size."""

    def __init__(self, message: str = "Uploaded image exceeds maximum allowed size.") -> None:
        super().__init__(message, status_code=413, error_code="image_too_large")


class CorruptedImageError(ImageProcessingError):
    """Raised when an image file is corrupted or cannot be decoded."""

    def __init__(self, message: str = "Image file is corrupted or unreadable.") -> None:
        super().__init__(message, status_code=400, error_code="corrupted_image")


class ImageNotFoundError(ImageProcessingError):
    """Raised when a requested image cannot be found in storage."""

    def __init__(self, message: str = "Requested image was not found.") -> None:
        super().__init__(message, status_code=404, error_code="image_not_found")


class ImageLoadError(ImageProcessingError):
    """Raised when loading an image from disk fails."""

    def __init__(self, message: str = "Unable to load image.") -> None:
        super().__init__(message, status_code=422, error_code="image_load_error")


class ImageOperationError(ImageProcessingError):
    """Raised when a requested preprocessing or annotation operation is invalid."""

    def __init__(self, message: str = "Invalid image processing operation.") -> None:
        super().__init__(message, status_code=400, error_code="image_operation_error")


class OCRError(Exception):
    """Base exception for Tesseract OCR configuration and execution errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: str = "ocr_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class TesseractNotInstalledError(OCRError):
    """Raised when Tesseract OCR executable is missing or not reachable."""

    def __init__(
        self,
        message: str = (
            "Tesseract OCR executable was not found. Install Tesseract OCR and/or set TESSERACT_CMD."
        ),
    ) -> None:
        super().__init__(message, status_code=503, error_code="tesseract_not_installed")


class OCRLanguageError(OCRError):
    """Raised when a requested OCR language code is invalid or its tessdata pack is missing."""

    def __init__(self, message: str = "Requested OCR language is invalid or unavailable.") -> None:
        super().__init__(message, status_code=400, error_code="ocr_language_error")


class OCRExecutionError(OCRError):
    """Raised when Tesseract fails while processing an image."""

    def __init__(self, message: str = "OCR text extraction failed.") -> None:
        super().__init__(message, status_code=500, error_code="ocr_execution_error")


class OCRResultNotFoundError(OCRError):
    """Raised when previously saved OCR results for an image_id do not exist."""

    def __init__(self, message: str = "OCR results not found for this image.") -> None:
        super().__init__(message, status_code=404, error_code="ocr_result_not_found")


class PromptError(Exception):
    """Base exception for System Prompt loading and validation errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: str = "prompt_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class InvalidAgentNameError(PromptError):
    """Raised when an Agent name is invalid or contains unsafe path characters."""

    def __init__(self, message: str = "Invalid agent prompt name.") -> None:
        super().__init__(message, status_code=400, error_code="invalid_agent_name")


class PromptNotFoundError(PromptError):
    """Raised when the requested System Prompt file does not exist or is empty."""

    def __init__(self, message: str = "System prompt file was not found.") -> None:
        super().__init__(message, status_code=404, error_code="prompt_not_found")


class PromptValidationError(PromptError):
    """Raised when one or more System Prompt files fail structural validation."""

    def __init__(self, message: str = "System prompt validation failed.") -> None:
        super().__init__(message, status_code=422, error_code="prompt_validation_error")


class AgentResultNotFoundError(PromptError):
    """Raised when saved analysis results for an agent and image_id do not exist."""

    def __init__(self, message: str = "Agent analysis results not found for this image.") -> None:
        super().__init__(message, status_code=404, error_code="agent_result_not_found")


class AgentInputError(PromptError):
    """Raised when required screenshot or agent input data is missing or invalid."""

    def __init__(
        self,
        message: str = "Missing required screenshot or analysis input data.",
    ) -> None:
        super().__init__(message, status_code=400, error_code="agent_input_error")


class BrowserError(Exception):
    """Base exception for Playwright browser automation errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: str = "browser_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class BrowserInvalidURLError(BrowserError):
    """Raised when a supplied URL is malformed or uses an unsupported scheme."""

    def __init__(self, message: str = "Invalid website URL provided for browser analysis.") -> None:
        super().__init__(message, status_code=400, error_code="browser_invalid_url")


class BrowserNavigationError(BrowserError):
    """Raised when navigating to a target URL fails."""

    def __init__(self, message: str = "Failed to navigate to the target website URL.") -> None:
        super().__init__(message, status_code=502, error_code="browser_navigation_error")


class BrowserTimeoutError(BrowserError):
    """Raised when Playwright navigation or interaction exceeds the configured timeout."""

    def __init__(self, message: str = "Browser operation timed out.") -> None:
        super().__init__(message, status_code=504, error_code="browser_timeout")


class ValidationPipelineError(Exception):
    """Raised when the Phase 10 validation pipeline encounters invalid input or internal failure."""

    def __init__(
        self,
        message: str = "Validation pipeline execution failed.",
        *,
        status_code: int = 422,
        error_code: str = "validation_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class AnalysisNotFoundError(Exception):
    """Raised when a requested persisted analysis run ID cannot be found."""

    def __init__(self, message: str = "Analysis record not found.") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = 404
        self.error_code = "analysis_not_found"


class AnalysisCancelledError(Exception):
    """Raised internally when an active analysis run is cancelled by the user."""

    def __init__(self, message: str = "Analysis was cancelled by user.") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = 499
        self.error_code = "analysis_cancelled"


class ReportGenerationError(Exception):
    """Raised when report building, schema validation, or persistence fails."""

    def __init__(
        self,
        message: str = "Report generation failed.",
        *,
        status_code: int = 422,
        error_code: str = "report_generation_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
