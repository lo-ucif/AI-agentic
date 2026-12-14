"""Unit tests for LLMClient initialization, completion, and error handling."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    RateLimitError,
)
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMInvalidModelError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTimeoutError,
)
from app.services.llm_client import LLMClient


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "llm_provider": "groq",
        "llm_api_key": "gsk_test_dummy_key_123456",
        "llm_base_url": "https://api.groq.com/openai/v1",
        "llm_model": "llama-3.3-70b-versatile",
        "llm_temperature": 0.2,
        "llm_max_tokens": 500,
        "llm_timeout": 30.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_http_response(status_code: int, headers: dict[str, str] | None = None) -> httpx.Response:
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return httpx.Response(status_code=status_code, headers=headers or {}, request=request)


def test_client_initialization_uses_settings() -> None:
    """Verify LLMClient validates config and initializes OpenAI SDK with expected args."""
    cfg = _make_settings()
    with patch("app.services.llm_client.OpenAI") as mock_openai:
        client = LLMClient(settings=cfg)

    mock_openai.assert_called_once_with(
        api_key="gsk_test_dummy_key_123456",
        base_url="https://api.groq.com/openai/v1",
        timeout=30.0,
        max_retries=0,
    )
    assert client.provider == "groq"
    assert client.default_model == "llama-3.3-70b-versatile"


def test_client_initialization_fails_when_unconfigured() -> None:
    """Verify LLMClient rejects missing credentials."""
    cfg = _make_settings(llm_api_key="")
    with pytest.raises(LLMConfigurationError):
        LLMClient(settings=cfg)


def test_chat_completion_success_and_model_override() -> None:
    """Verify successful completion returns normalized content, model, and usage."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.return_value = SimpleNamespace(
        model="custom-agent-model",
        choices=[SimpleNamespace(message=SimpleNamespace(content="  Usability measures ease of use.  "))],
        usage=SimpleNamespace(prompt_tokens=18, completion_tokens=9),
    )

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    result = client.chat_completion(
        [{"role": "user", "content": "Define usability."}],
        model="custom-agent-model",
        temperature=0.1,
        max_tokens=128,
    )

    assert result.model == "custom-agent-model"
    assert result.content == "Usability measures ease of use."
    assert result.input_tokens == 18
    assert result.output_tokens == 9
    mock_sdk.chat.completions.create.assert_called_once()


def test_chat_completion_authentication_error() -> None:
    """Verify invalid API key / auth failure maps to LLMAuthenticationError without leaking key."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.side_effect = AuthenticationError(
        message="Invalid API key gsk_test_dummy_key_123456",
        response=_make_http_response(401),
        body=None,
    )

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMAuthenticationError) as exc_info:
        client.chat_completion([{"role": "user", "content": "Hello"}])

    assert "gsk_test_dummy_key_123456" not in exc_info.value.message


def test_chat_completion_rate_limit_error_respects_retry_after() -> None:
    """Verify 429 rate limit extracts Retry-After and maps to LLMRateLimitError."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.side_effect = RateLimitError(
        message="Rate limit exceeded",
        response=_make_http_response(429, headers={"Retry-After": "12"}),
        body=None,
    )

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMRateLimitError) as exc_info:
        client.chat_completion([{"role": "user", "content": "Hello"}])

    assert exc_info.value.status_code == 429
    assert exc_info.value.retry_after == pytest.approx(12.0)
    assert "12" in exc_info.value.message
    assert "quota" in exc_info.value.message.lower()


def test_chat_completion_timeout_error() -> None:
    """Verify timeout errors map to LLMTimeoutError."""
    mock_sdk = MagicMock()
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    mock_sdk.chat.completions.create.side_effect = APITimeoutError(request=request)

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMTimeoutError) as exc_info:
        client.chat_completion([{"role": "user", "content": "Hello"}])

    assert exc_info.value.status_code == 504


def test_chat_completion_connection_error() -> None:
    """Verify network connection failures map to LLMConnectionError."""
    mock_sdk = MagicMock()
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    mock_sdk.chat.completions.create.side_effect = APIConnectionError(request=request)

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMConnectionError) as exc_info:
        client.chat_completion([{"role": "user", "content": "Hello"}])

    assert exc_info.value.status_code == 503


def test_chat_completion_invalid_model_error() -> None:
    """Verify unknown/invalid model errors map to LLMInvalidModelError."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.side_effect = NotFoundError(
        message="The model `missing-model` does not exist",
        response=_make_http_response(404),
        body=None,
    )

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMInvalidModelError) as exc_info:
        client.chat_completion([{"role": "user", "content": "Hello"}], model="missing-model")

    assert exc_info.value.status_code == 400


def test_chat_completion_request_too_large_error() -> None:
    """Verify 413 or context-length errors map to LLMRequestTooLargeError."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.side_effect = BadRequestError(
        message="Request too large for model: context_length_exceeded",
        response=_make_http_response(400),
        body=None,
    )

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMRequestTooLargeError) as exc_info:
        client.chat_completion([{"role": "user", "content": "x" * 10000}])

    assert exc_info.value.status_code == 413
    assert "reduce" in exc_info.value.message.lower()


def test_chat_completion_provider_error_500() -> None:
    """Verify unexpected upstream HTTP errors map to LLMProviderError."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.side_effect = APIStatusError(
        message="Internal server error",
        response=_make_http_response(500),
        body=None,
    )

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMProviderError) as exc_info:
        client.chat_completion([{"role": "user", "content": "Hello"}])

    assert exc_info.value.status_code == 502


@pytest.mark.parametrize(
    "fake_response",
    [
        SimpleNamespace(model="m", choices=[]),
        SimpleNamespace(model="m", choices=[SimpleNamespace(message=SimpleNamespace(content=None))]),
        SimpleNamespace(model="m", choices=[SimpleNamespace(message=SimpleNamespace(content="   "))]),
    ],
)
def test_chat_completion_empty_response_error(fake_response: SimpleNamespace) -> None:
    """Verify empty choices or blank content raises LLMEmptyResponseError."""
    mock_sdk = MagicMock()
    mock_sdk.chat.completions.create.return_value = fake_response

    client = LLMClient(settings=_make_settings(), client=mock_sdk)
    with pytest.raises(LLMEmptyResponseError):
        client.chat_completion([{"role": "user", "content": "Hello"}])
