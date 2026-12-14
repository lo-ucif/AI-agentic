"""High-level LLM service functions for prompt execution and connection checks."""

from typing import Any

from app.core.config import Settings, get_settings
from app.services.llm_client import LLMClient, LLMCompletionResult


def _format_response(result: LLMCompletionResult) -> dict[str, Any]:
    """Format an LLMCompletionResult into the standard service dictionary."""
    usage: dict[str, int | None] | None = None
    if result.input_tokens is not None or result.output_tokens is not None:
        usage = {
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        }

    return {
        "success": True,
        "model": result.model,
        "content": result.content,
        "usage": usage,
    }


class LLMService:
    """Reusable high-level text generation service backed by LLMClient."""

    def __init__(
        self,
        client: LLMClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client or LLMClient(settings=self._settings)

    def generate_response(
        self,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Generate a text response for a single user prompt."""
        if not prompt or not prompt.strip():
            raise ValueError("Prompt must not be empty.")

        result = self._client.chat_completion(
            messages=[{"role": "user", "content": prompt}],
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        return _format_response(result)

    def generate_response_with_system_prompt(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Generate a text response using explicit system and user prompts."""
        if not system_prompt or not system_prompt.strip():
            raise ValueError("System prompt must not be empty.")
        if not user_prompt or not user_prompt.strip():
            raise ValueError("User prompt must not be empty.")

        result = self._client.chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        return _format_response(result)

    def test_connection(self) -> dict[str, Any]:
        """Verify connectivity with the configured LLM provider using a minimal prompt."""
        return self.generate_response(
            "Reply with OK to confirm connectivity.",
            max_tokens=min(self._settings.llm_max_tokens, 32),
        )


def get_llm_service() -> LLMService:
    """FastAPI dependency provider returning an initialized LLMService."""
    return LLMService()


def generate_response(
    prompt: str,
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Convenience wrapper calling LLMService.generate_response."""
    return get_llm_service().generate_response(
        prompt,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
    )


def generate_response_with_system_prompt(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Convenience wrapper calling LLMService.generate_response_with_system_prompt."""
    return get_llm_service().generate_response_with_system_prompt(
        system_prompt,
        user_prompt,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
    )


def test_connection() -> dict[str, Any]:
    """Convenience wrapper calling LLMService.test_connection."""
    return get_llm_service().test_connection()
