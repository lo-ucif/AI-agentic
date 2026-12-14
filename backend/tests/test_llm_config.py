"""Unit tests for Phase 02 LLM configuration loading and validation."""

import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import LLMConfigurationError, sanitize_error_message


def test_config_loads_llm_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify LLM configuration fields are loaded properly from environment variables."""
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "gsk_test_secret_value_123456")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1/")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setenv("LLM_TEMPERATURE", "0.3")
    monkeypatch.setenv("LLM_MAX_TOKENS", "512")
    monkeypatch.setenv("LLM_TIMEOUT", "45")

    get_settings.cache_clear()
    loaded = get_settings()

    assert loaded.llm_provider == "groq"
    assert loaded.get_llm_api_key() == "gsk_test_secret_value_123456"
    assert loaded.llm_base_url == "https://api.groq.com/openai/v1"
    assert loaded.llm_model == "llama-3.3-70b-versatile"
    assert loaded.llm_temperature == pytest.approx(0.3)
    assert loaded.llm_max_tokens == 512
    assert loaded.llm_timeout == pytest.approx(45.0)
    assert loaded.is_llm_configured() is True
    loaded.validate_llm_config()

    # Secret must never appear in repr or str
    assert "gsk_test_secret_value_123456" not in repr(loaded)
    assert "gsk_test_secret_value_123456" not in str(loaded)

    get_settings.cache_clear()


def test_config_missing_required_fields_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify validate_llm_config raises LLMConfigurationError when required settings are missing."""
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_MODEL", "")

    cfg = Settings()
    assert cfg.is_llm_configured() is False

    with pytest.raises(LLMConfigurationError) as exc_info:
        cfg.validate_llm_config()

    assert "LLM_PROVIDER" in exc_info.value.message
    assert "LLM_API_KEY" in exc_info.value.message
    assert "LLM_MODEL" in exc_info.value.message


def test_config_invalid_numeric_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify invalid numeric or URL settings are rejected."""
    monkeypatch.setenv("LLM_TEMPERATURE", "not-a-float")
    with pytest.raises(LLMConfigurationError):
        Settings()

    monkeypatch.setenv("LLM_TEMPERATURE", "3.5")
    with pytest.raises(ValueError):
        Settings()

    monkeypatch.setenv("LLM_TEMPERATURE", "0.2")
    monkeypatch.setenv("LLM_BASE_URL", "not-a-url")
    with pytest.raises(ValueError):
        Settings()


def test_sanitize_error_message_masks_keys() -> None:
    """Verify API keys are scrubbed from error messages."""
    secret = "gsk_supersecretkey1234567890"
    raw = f"Invalid API key provided: {secret} and sk-anothersecret12345"
    cleaned = sanitize_error_message(raw, secret=secret)

    assert secret not in cleaned
    assert "sk-anothersecret12345" not in cleaned
    assert "[REDACTED]" in cleaned


def test_config_reads_groq_api_key_and_resolves_default_groq_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify GROQ_API_KEY fallback and default Groq base URL resolution when LLM_PROVIDER=groq."""
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_groq_fallback_secret_987654")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-20b")

    cfg = Settings()
    assert cfg.get_llm_api_key() == "gsk_groq_fallback_secret_987654"
    assert cfg.resolve_llm_base_url() == "https://api.groq.com/openai/v1"
    assert cfg.is_llm_configured() is True
    cfg.validate_llm_config()
