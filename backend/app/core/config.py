"""Minimal application configuration for Phase 01 setup."""

from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env")


def _parse_bool(value: str | None, default: bool = True) -> bool:
    """Parse a boolean environment variable string safely."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings(BaseModel):
    """Application settings loaded from environment variables."""

    project_name: str = os.getenv("PROJECT_NAME", "Usability Evaluator")
    environment: str = os.getenv("ENVIRONMENT", "development")
    debug: bool = _parse_bool(os.getenv("DEBUG"), default=True)
    phase: str = "01"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
