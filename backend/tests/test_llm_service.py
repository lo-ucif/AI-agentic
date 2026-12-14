"""Unit tests for LLMService, FastAPI LLM endpoints, and optional live integration test."""

import os
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.core.exceptions import LLMAuthenticationError, LLMRateLimitError
from app.main import app
from app.services.llm_client import LLMCompletionResult
from app.services.llm_service import LLMService, get_llm_service


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "llm_provider": "groq",
        "llm_api_key": "gsk_secret_should_never_leak_987654",
        "llm_base_url": "https://api.groq.com/openai/v1",
        "llm_model": "llama-3.3-70b-versatile",
        "llm_temperature": 0.2,
        "llm_max_tokens": 1000,
        "llm_timeout": 60.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_service_generate_response_with_usage() -> None:
    """Verify generate_response returns structured output including token usage."""
    mock_client = MagicMock()
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="llama-3.3-70b-versatile",
        content="Usability measures effectiveness, efficiency, and satisfaction.",
        input_tokens=20,
        output_tokens=12,
    )

    service = LLMService(client=mock_client, settings=_make_settings())
    result = service.generate_response("Explain usability.")

    assert result == {
        "success": True,
        "model": "llama-3.3-70b-versatile",
        "content": "Usability measures effectiveness, efficiency, and satisfaction.",
        "usage": {
            "input_tokens": 20,
            "output_tokens": 12,
        },
    }


def test_service_generate_response_without_usage() -> None:
    """Verify generate_response handles unavailable token usage gracefully."""
    mock_client = MagicMock()
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="custom-model",
        content="Response without usage metadata.",
        input_tokens=None,
        output_tokens=None,
    )

    service = LLMService(client=mock_client, settings=_make_settings())
    result = service.generate_response("Hello")

    assert result == {
        "success": True,
        "model": "custom-model",
        "content": "Response without usage metadata.",
        "usage": None,
    }


def test_service_generate_response_with_system_prompt_and_test_connection() -> None:
    """Verify system+user prompting and test_connection helper."""
    mock_client = MagicMock()
    mock_client.chat_completion.return_value = LLMCompletionResult(
        model="llama-3.3-70b-versatile",
        content="OK",
        input_tokens=10,
        output_tokens=1,
    )

    service = LLMService(client=mock_client, settings=_make_settings())
    sys_result = service.generate_response_with_system_prompt(
        "You are a concise assistant.",
        "Say OK.",
    )
    assert sys_result["success"] is True
    assert sys_result["content"] == "OK"
    sent_messages = mock_client.chat_completion.call_args.kwargs["messages"]
    assert sent_messages == [
        {"role": "system", "content": "You are a concise assistant."},
        {"role": "user", "content": "Say OK."},
    ]

    conn_result = service.test_connection()
    assert conn_result["success"] is True
    assert conn_result["content"] == "OK"


def test_llm_status_endpoint_hides_api_key() -> None:
    """Verify GET /api/v1/llm/status returns provider/model and never exposes the API key."""
    fake_settings = _make_settings()
    app.dependency_overrides[get_settings] = lambda: fake_settings
    try:
        client = TestClient(app)
        response = client.get("/api/v1/llm/status")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["configured"] is True
    assert data["provider"] == "groq"
    assert data["model"] == "llama-3.3-70b-versatile"
    assert data["base_url"] == "https://api.groq.com/openai/v1"
    assert "llm_api_key" not in data
    assert "api_key" not in data
    assert "gsk_secret_should_never_leak_987654" not in response.text


def test_llm_test_endpoint_success() -> None:
    """Verify POST /api/v1/llm/test returns expected JSON using mocked service."""
    mock_service = MagicMock(spec=LLMService)
    mock_service.generate_response.return_value = {
        "success": True,
        "model": "llama-3.3-70b-versatile",
        "content": "Usability refers to how easily users achieve their goals.",
        "usage": {"input_tokens": 14, "output_tokens": 11},
    }

    app.dependency_overrides[get_llm_service] = lambda: mock_service
    try:
        client = TestClient(app)
        response = client.post(
            "/api/v1/llm/test",
            json={"prompt": "Explain what usability means in UI/UX design."},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "model": "llama-3.3-70b-versatile",
        "response": "Usability refers to how easily users achieve their goals.",
    }


def test_llm_test_endpoint_maps_llm_errors() -> None:
    """Verify POST /api/v1/llm/test translates LLMError subclasses into proper HTTP responses."""
    mock_service = MagicMock(spec=LLMService)
    mock_service.generate_response.side_effect = LLMRateLimitError(
        "Rate limit exceeded. Please wait 5 seconds.",
        retry_after=5.0,
    )

    app.dependency_overrides[get_llm_service] = lambda: mock_service
    try:
        client = TestClient(app)
        rate_resp = client.post("/api/v1/llm/test", json={"prompt": "Hello"})
    finally:
        app.dependency_overrides.clear()

    assert rate_resp.status_code == 429
    assert rate_resp.headers.get("retry-after") == "5"
    assert rate_resp.json()["error"] == "rate_limit_error"

    mock_service_auth = MagicMock(spec=LLMService)
    mock_service_auth.generate_response.side_effect = LLMAuthenticationError()
    app.dependency_overrides[get_llm_service] = lambda: mock_service_auth
    try:
        client = TestClient(app)
        auth_resp = client.post("/api/v1/llm/test", json={"prompt": "Hello"})
    finally:
        app.dependency_overrides.clear()

    assert auth_resp.status_code == 401
    assert auth_resp.json()["error"] == "authentication_error"


@pytest.mark.skipif(
    os.getenv("RUN_LLM_INTEGRATION") != "1",
    reason="Manual integration test skipped by default; set RUN_LLM_INTEGRATION=1 to run against live LLM API.",
)
def test_manual_live_llm_integration() -> None:
    """Manual integration test that calls the real configured LLM API from backend/.env."""
    get_settings.cache_clear()
    live_settings = get_settings()
    live_settings.validate_llm_config()

    service = LLMService(settings=live_settings)
    result = service.test_connection()

    assert result["success"] is True
    assert isinstance(result["content"], str)
    assert len(result["content"].strip()) > 0
