"""Application, LLM, and image processing configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr, field_validator

from app.core.exceptions import LLMConfigurationError

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env", override=False)

DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_TOKENROUTER_BASE_URL = "https://api.tokenrouter.com/v1"
DEFAULT_PROVIDER_BASE_URLS: dict[str, str] = {
    "groq": DEFAULT_GROQ_BASE_URL,
    "tokenrouter": DEFAULT_TOKENROUTER_BASE_URL,
}


def _parse_bool(value: str | None, default: bool = True) -> bool:
    """Parse a boolean environment variable string safely."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_str(name: str, default: str = "") -> str:
    """Read and strip a string environment variable."""
    return os.getenv(name, default).strip()


def _env_float(name: str, default: float) -> float:
    """Read a float environment variable with validation."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise LLMConfigurationError(f"Environment variable {name} must be a valid number.") from exc


def _env_int(name: str, default: int) -> int:
    """Read an integer environment variable with validation."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise LLMConfigurationError(f"Environment variable {name} must be a valid integer.") from exc


def _env_list(name: str, default: str) -> list[str]:
    """Read a comma-separated environment variable into normalized uppercase items."""
    raw = os.getenv(name)
    source = raw if raw is not None and raw.strip() else default
    return [item.strip().upper() for item in source.split(",") if item.strip()]


class Settings(BaseModel):
    """Application settings loaded from environment variables."""

    project_name: str = Field(default_factory=lambda: _env_str("PROJECT_NAME", "Usability Evaluator"))
    environment: str = Field(default_factory=lambda: _env_str("ENVIRONMENT", "development"))
    debug: bool = Field(default_factory=lambda: _parse_bool(os.getenv("DEBUG"), default=True))
    phase: str = "01"

    llm_provider: str = Field(default_factory=lambda: _env_str("LLM_PROVIDER", ""))
    llm_api_key: SecretStr = Field(
        default_factory=lambda: SecretStr(
            _env_str("LLM_API_KEY", "")
            or (_env_str("GROQ_API_KEY", "") if _env_str("LLM_PROVIDER", "").lower() == "groq" else "")
        )
    )
    groq_api_key: SecretStr = Field(default_factory=lambda: SecretStr(_env_str("GROQ_API_KEY", "")))
    llm_base_url: str = Field(
        default_factory=lambda: _env_str("LLM_BASE_URL", ""),
        validate_default=True,
    )
    llm_model: str = Field(default_factory=lambda: _env_str("LLM_MODEL", ""))
    llm_temperature: float = Field(
        default_factory=lambda: _env_float("LLM_TEMPERATURE", 0.2),
        validate_default=True,
    )
    llm_max_tokens: int = Field(
        default_factory=lambda: _env_int("LLM_MAX_TOKENS", 1000),
        validate_default=True,
    )
    llm_timeout: float = Field(
        default_factory=lambda: _env_float("LLM_TIMEOUT", 60.0),
        validate_default=True,
    )
    llm_supports_vision: bool | None = Field(
        default_factory=lambda: (
            _parse_bool(os.getenv("LLM_SUPPORTS_VISION"))
            if os.getenv("LLM_SUPPORTS_VISION") and os.getenv("LLM_SUPPORTS_VISION", "").strip()
            else None
        )
    )
    llm_max_concurrent_per_key: int = Field(
        default_factory=lambda: _env_int("LLM_MAX_CONCURRENT_PER_KEY", 2),
        validate_default=True,
    )
    llm_max_retries: int = Field(
        default_factory=lambda: _env_int("LLM_MAX_RETRIES", 2),
        validate_default=True,
    )
    ocr_max_elements: int = Field(
        default_factory=lambda: _env_int("OCR_MAX_ELEMENTS", 60),
        validate_default=True,
    )
    ocr_max_text_chars: int = Field(
        default_factory=lambda: _env_int("OCR_MAX_TEXT_CHARS", 2500),
        validate_default=True,
    )
    agent_configs: dict[str, dict[str, Any]] = Field(default_factory=dict)

    max_image_size_mb: float = Field(
        default_factory=lambda: _env_float("MAX_IMAGE_SIZE_MB", 10.0),
        validate_default=True,
    )
    upload_dir: str = Field(
        default_factory=lambda: _env_str("UPLOAD_DIR", "storage/uploads"),
        validate_default=True,
    )
    processed_dir: str = Field(
        default_factory=lambda: _env_str("PROCESSED_DIR", "storage/processed"),
        validate_default=True,
    )
    annotated_dir: str = Field(
        default_factory=lambda: _env_str("ANNOTATED_DIR", "storage/annotated"),
        validate_default=True,
    )
    supported_image_formats: list[str] = Field(
        default_factory=lambda: _env_list("SUPPORTED_IMAGE_FORMATS", "PNG,JPG,JPEG,WEBP"),
        validate_default=True,
    )

    tesseract_cmd: str = Field(default_factory=lambda: _env_str("TESSERACT_CMD", ""))
    ocr_default_language: str = Field(
        default_factory=lambda: _env_str("OCR_DEFAULT_LANGUAGE", "eng+fra"),
        validate_default=True,
    )
    ocr_default_psm: int = Field(
        default_factory=lambda: _env_int("OCR_DEFAULT_PSM", 6),
        validate_default=True,
    )
    ocr_dir: str = Field(
        default_factory=lambda: _env_str("OCR_DIR", "storage/ocr"),
        validate_default=True,
    )
    perception_dir: str = Field(
        default_factory=lambda: _env_str("PERCEPTION_DIR", "storage/perception"),
        validate_default=True,
    )

    browser_type: str = Field(
        default_factory=lambda: _env_str("BROWSER_TYPE", "chromium").lower(),
        validate_default=True,
    )
    browser_headless: bool = Field(
        default_factory=lambda: _parse_bool(os.getenv("BROWSER_HEADLESS"), default=True)
    )
    browser_timeout_ms: int = Field(
        default_factory=lambda: _env_int("BROWSER_TIMEOUT_MS", 15000),
        validate_default=True,
    )
    browser_viewport_width: int = Field(
        default_factory=lambda: _env_int("BROWSER_VIEWPORT_WIDTH", 1280),
        validate_default=True,
    )
    browser_viewport_height: int = Field(
        default_factory=lambda: _env_int("BROWSER_VIEWPORT_HEIGHT", 720),
        validate_default=True,
    )
    browser_screenshots_dir: str = Field(
        default_factory=lambda: _env_str("BROWSER_SCREENSHOTS_DIR", "data/browser_screenshots"),
        validate_default=True,
    )
    analyses_dir: str = Field(
        default_factory=lambda: _env_str("ANALYSES_DIR", "storage/analyses"),
        validate_default=True,
    )
    reports_dir: str = Field(
        default_factory=lambda: _env_str("REPORTS_DIR", "storage/reports"),
        validate_default=True,
    )
    report_version: str = Field(
        default_factory=lambda: _env_str("REPORT_VERSION", "1.0.0"),
        validate_default=True,
    )
    cors_origins: str = Field(
        default_factory=lambda: _env_str(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
        )
    )

    validation_confidence_high: float = Field(
        default_factory=lambda: _env_float("VALIDATION_CONFIDENCE_HIGH", 0.90),
        validate_default=True,
    )
    validation_confidence_good: float = Field(
        default_factory=lambda: _env_float("VALIDATION_CONFIDENCE_GOOD", 0.75),
        validate_default=True,
    )
    validation_confidence_moderate: float = Field(
        default_factory=lambda: _env_float("VALIDATION_CONFIDENCE_MODERATE", 0.50),
        validate_default=True,
    )
    validation_duplicate_threshold: float = Field(
        default_factory=lambda: _env_float("VALIDATION_DUPLICATE_SIMILARITY_THRESHOLD", 0.55),
        validate_default=True,
    )

    @field_validator("llm_temperature")
    @classmethod
    def _validate_temperature(cls, value: float) -> float:
        if not 0.0 <= value <= 2.0:
            raise ValueError("LLM_TEMPERATURE must be between 0.0 and 2.0.")
        return value

    @field_validator("llm_max_tokens")
    @classmethod
    def _validate_max_tokens(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("LLM_MAX_TOKENS must be greater than 0.")
        return value

    @field_validator("llm_timeout")
    @classmethod
    def _validate_timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("LLM_TIMEOUT must be greater than 0.")
        return value

    @field_validator("llm_base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            return ""
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("LLM_BASE_URL must be a valid HTTP/HTTPS URL.")
        return cleaned.rstrip("/")

    @field_validator("max_image_size_mb")
    @classmethod
    def _validate_max_image_size(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("MAX_IMAGE_SIZE_MB must be greater than 0.")
        return value

    @field_validator(
        "upload_dir",
        "processed_dir",
        "annotated_dir",
        "ocr_dir",
        "perception_dir",
        "browser_screenshots_dir",
        "analyses_dir",
        "reports_dir",
    )
    @classmethod
    def _validate_dir_not_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Storage directory path must not be empty.")
        return cleaned

    @field_validator("ocr_default_language")
    @classmethod
    def _validate_ocr_language(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("OCR_DEFAULT_LANGUAGE must not be empty.")
        return cleaned

    @field_validator("ocr_default_psm")
    @classmethod
    def _validate_ocr_psm(cls, value: int) -> int:
        if not 0 <= value <= 13:
            raise ValueError("OCR_DEFAULT_PSM must be between 0 and 13.")
        return value

    @field_validator(
        "validation_confidence_high",
        "validation_confidence_good",
        "validation_confidence_moderate",
        "validation_duplicate_threshold",
    )
    @classmethod
    def _validate_unit_threshold(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("Validation threshold values must be between 0.0 and 1.0.")
        return value

    @field_validator("supported_image_formats")
    @classmethod
    def _validate_supported_formats(cls, value: list[str]) -> list[str]:
        normalized = [fmt.strip().upper() for fmt in value if fmt.strip()]
        if not normalized:
            raise ValueError("SUPPORTED_IMAGE_FORMATS must contain at least one image format.")
        return normalized

    @property
    def max_image_size_bytes(self) -> int:
        """Maximum allowed upload size in bytes."""
        return int(self.max_image_size_mb * 1024 * 1024)

    def _resolve_dir(self, path_str: str) -> Path:
        path = Path(path_str)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    def get_upload_dir(self) -> Path:
        """Return resolved upload storage directory, creating it if missing."""
        return self._resolve_dir(self.upload_dir)

    def get_processed_dir(self) -> Path:
        """Return resolved processed image directory, creating it if missing."""
        return self._resolve_dir(self.processed_dir)

    def get_annotated_dir(self) -> Path:
        """Return resolved annotated image directory, creating it if missing."""
        return self._resolve_dir(self.annotated_dir)

    @field_validator("browser_type")
    @classmethod
    def _validate_browser_type(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in {"chromium", "firefox", "webkit"}:
            raise ValueError("BROWSER_TYPE must be one of: chromium, firefox, webkit.")
        return cleaned

    @field_validator("browser_timeout_ms", "browser_viewport_width", "browser_viewport_height")
    @classmethod
    def _validate_browser_positive_ints(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Browser timeout and viewport dimensions must be greater than 0.")
        return value

    def get_ocr_dir(self) -> Path:
        """Return resolved OCR result directory, creating it if missing."""
        return self._resolve_dir(self.ocr_dir)

    def get_perception_dir(self) -> Path:
        """Return resolved perception agent result directory, creating it if missing."""
        return self._resolve_dir(self.perception_dir)

    def get_browser_screenshots_dir(self) -> Path:
        """Return resolved browser screenshots directory, creating it if missing."""
        return self._resolve_dir(self.browser_screenshots_dir)

    def get_analyses_dir(self) -> Path:
        """Return resolved analysis runs storage directory, creating it if missing."""
        return self._resolve_dir(self.analyses_dir)

    def get_reports_dir(self) -> Path:
        """Return resolved generated reports storage directory, creating it if missing."""
        return self._resolve_dir(self.reports_dir)

    def get_cors_origins(self) -> list[str]:
        """Return allowed CORS frontend origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def get_llm_api_key(self) -> str:
        """Return the raw API key string without exposing it in repr/logs."""
        return self.llm_api_key.get_secret_value().strip()

    def resolve_llm_base_url(self) -> str:
        """Return configured LLM_BASE_URL or well-known default for the selected provider."""
        if self.llm_base_url:
            return self.llm_base_url.rstrip("/")
        return DEFAULT_PROVIDER_BASE_URLS.get(self.llm_provider.strip().lower(), "")

    def is_llm_configured(self) -> bool:
        """Return True when the minimum required LLM settings are present."""
        has_base_url = bool(self.resolve_llm_base_url()) or self.llm_provider.lower() == "openai"
        return bool(self.llm_provider and self.get_llm_api_key() and self.llm_model and has_base_url)

    def validate_llm_config(self) -> None:
        """Validate required LLM configuration before creating or calling an LLM client."""
        missing: list[str] = []
        if not self.llm_provider:
            missing.append("LLM_PROVIDER")
        if not self.get_llm_api_key():
            missing.append("LLM_API_KEY")
        if not self.llm_model:
            missing.append("LLM_MODEL")
        if not self.resolve_llm_base_url() and self.llm_provider.lower() != "openai":
            missing.append("LLM_BASE_URL")

        if missing:
            raise LLMConfigurationError(
                f"Missing required LLM configuration: {', '.join(missing)}. "
                "Please configure them in backend/.env."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
