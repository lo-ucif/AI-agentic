"""FastAPI application entry point for Usability Evaluator."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router as api_v1_router
from app.api.routes.analyses import router as analyses_router
from app.core.config import settings
from app.core.exceptions import (
    AnalysisNotFoundError,
    BrowserError,
    ImageProcessingError,
    LLMError,
    OCRError,
    ReportGenerationError,
    ValidationPipelineError,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Validate configuration state cleanly at application startup."""
    if settings.is_llm_configured():
        logger.info(
            "Startup check: LLM configured provider=%s model=%s",
            settings.llm_provider,
            settings.llm_model,
        )
    else:
        logger.warning(
            "Startup check: LLM configuration is incomplete. "
            "Set LLM_PROVIDER, LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL in backend/.env."
        )
    yield


app = FastAPI(
    title=settings.project_name,
    debug=settings.debug,
    version="0.5.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(LLMError)
async def llm_error_handler(_: Request, exc: LLMError) -> JSONResponse:
    """Convert LLMError exceptions into structured HTTP responses without leaking secrets."""
    headers: dict[str, str] = {}
    if exc.retry_after is not None:
        headers["Retry-After"] = str(
            int(exc.retry_after) if exc.retry_after.is_integer() else exc.retry_after
        )

    content: dict[str, object] = {
        "success": False,
        "error": exc.error_code,
        "detail": exc.message,
    }
    if exc.retry_after is not None:
        content["retry_after"] = exc.retry_after

    return JSONResponse(status_code=exc.status_code, content=content, headers=headers or None)


@app.exception_handler(ImageProcessingError)
async def image_processing_error_handler(
    _: Request, exc: ImageProcessingError
) -> JSONResponse:
    """Convert ImageProcessingError exceptions into structured HTTP responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.error_code,
            "detail": exc.message,
        },
    )


@app.exception_handler(OCRError)
async def ocr_error_handler(_: Request, exc: OCRError) -> JSONResponse:
    """Convert OCRError exceptions into structured HTTP responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.error_code,
            "detail": exc.message,
        },
    )


@app.exception_handler(BrowserError)
async def browser_error_handler(_: Request, exc: BrowserError) -> JSONResponse:
    """Convert BrowserError exceptions into structured HTTP responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.error_code,
            "detail": exc.message,
        },
    )


@app.exception_handler(ValidationPipelineError)
async def validation_error_handler(_: Request, exc: ValidationPipelineError) -> JSONResponse:
    """Convert ValidationPipelineError exceptions into structured HTTP responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.error_code,
            "detail": exc.message,
        },
    )


@app.exception_handler(AnalysisNotFoundError)
async def analysis_not_found_handler(_: Request, exc: AnalysisNotFoundError) -> JSONResponse:
    """Convert AnalysisNotFoundError exceptions into 404 JSON responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.error_code,
            "detail": exc.message,
        },
    )


@app.exception_handler(ReportGenerationError)
async def report_generation_error_handler(
    _: Request, exc: ReportGenerationError
) -> JSONResponse:
    """Convert ReportGenerationError exceptions into structured JSON responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": exc.error_code,
            "detail": exc.message,
        },
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    """Return basic service health status."""
    return {
        "status": "ok",
        "project": settings.project_name,
        "phase": settings.phase,
    }


app.include_router(api_v1_router)
app.include_router(analyses_router)
