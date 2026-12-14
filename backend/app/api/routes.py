"""Phase 02 API routes for LLM configuration status and connection testing."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings, get_settings
from app.services.llm_service import LLMService, get_llm_service

router = APIRouter(prefix="/api/v1", tags=["LLM"])


class LLMStatusResponse(BaseModel):
    """Non-sensitive view of the active LLM configuration."""

    configured: bool
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    temperature: float
    max_tokens: int
    timeout: float


class LLMTestRequest(BaseModel):
    """Request payload for testing LLM text generation."""

    prompt: str = Field(
        ...,
        min_length=1,
        description="Text prompt sent to the configured LLM provider.",
        examples=["Explain what usability means in UI/UX design."],
    )

    @field_validator("prompt")
    @classmethod
    def _validate_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompt must not be empty or whitespace only.")
        return value


class LLMTestResponse(BaseModel):
    """Response payload returned by the LLM test endpoint."""

    success: bool = True
    model: str
    response: str


@router.get("/llm/status", response_model=LLMStatusResponse)
def get_llm_status(settings: Settings = Depends(get_settings)) -> LLMStatusResponse:
    """Return configured LLM provider and model without exposing the API key."""
    return LLMStatusResponse(
        configured=settings.is_llm_configured(),
        provider=settings.llm_provider or None,
        model=settings.llm_model or None,
        base_url=settings.llm_base_url or None,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_timeout,
    )


@router.post("/llm/test", response_model=LLMTestResponse)
def test_llm_connection(
    payload: LLMTestRequest,
    service: LLMService = Depends(get_llm_service),
) -> LLMTestResponse:
    """Send a test prompt to the configured LLM and return its generated response."""
    result = service.generate_response(payload.prompt)
    return LLMTestResponse(
        success=result["success"],
        model=result["model"],
        response=result["content"],
    )
