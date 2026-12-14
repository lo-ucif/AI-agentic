"""Reusable System Prompt loader and structural validator for the seven AI Agents."""

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import re

from app.core.exceptions import (
    InvalidAgentNameError,
    PromptNotFoundError,
    PromptValidationError,
)

PROMPTS_DIR = Path(__file__).resolve().parent

AGENT_PROMPT_NAMES: tuple[str, ...] = (
    "perception",
    "layout_analysis",
    "accessibility",
    "heuristic_evaluation",
    "interaction_simulation",
    "recommendation",
    "validation",
)

_SAFE_AGENT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")

_REQUIRED_MARKERS: dict[str, tuple[str, ...]] = {
    "objective": ("main objective", "objective"),
    "responsibilities": ("responsibilities",),
    "restrictions": ("scope and limitations", "restrictions"),
    "expected_output": ("output json schema", "expected output"),
    "evidence": ("evidence requirements", "insufficient evidence"),
    "json_output": ("valid json", "no markdown around json"),
}


@dataclass(slots=True)
class PromptValidationResult:
    """Validation report for a single Agent System Prompt file."""

    agent_name: str
    file_path: Path
    exists: bool
    is_valid: bool
    missing_requirements: list[str] = field(default_factory=list)


def validate_agent_name(agent_name: str) -> str:
    """Validate an agent identifier and block path traversal or unsafe filenames."""
    if not isinstance(agent_name, str):
        raise InvalidAgentNameError("Agent name must be a string.")

    cleaned = agent_name.strip()
    if not cleaned:
        raise InvalidAgentNameError("Agent name must not be empty.")

    if "/" in cleaned or "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
        raise InvalidAgentNameError(
            f"Unsafe agent name '{cleaned}': path separators and traversal sequences are not allowed."
        )

    if not _SAFE_AGENT_NAME_RE.match(cleaned):
        raise InvalidAgentNameError(
            f"Invalid agent name '{cleaned}'. Use lowercase letters, digits, and underscores only."
        )

    return cleaned


def _resolve_prompt_path(agent_name: str, prompts_dir: Path | None = None) -> Path:
    """Safely resolve a prompt .txt path inside prompts_dir."""
    safe_name = validate_agent_name(agent_name)
    base_dir = (prompts_dir or PROMPTS_DIR).resolve()
    candidate = (base_dir / f"{safe_name}.txt").resolve()

    if not candidate.is_relative_to(base_dir):
        raise InvalidAgentNameError("Resolved prompt path escapes prompts directory.")

    return candidate


@lru_cache(maxsize=16)
def _read_default_prompt_cached(agent_name: str) -> str:
    """Read and cache a prompt from the default PROMPTS_DIR."""
    path = _resolve_prompt_path(agent_name, PROMPTS_DIR)
    if not path.is_file():
        raise PromptNotFoundError(
            f"System prompt for agent '{agent_name}' was not found at '{path.name}'."
        )
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        raise PromptNotFoundError(f"System prompt file '{path.name}' is empty.")
    return content


def clear_prompt_cache() -> None:
    """Clear the cached prompt contents (useful after prompt edits or in tests)."""
    _read_default_prompt_cached.cache_clear()


def load_system_prompt(
    agent_name: str,
    *,
    prompts_dir: Path | None = None,
    use_cache: bool = True,
) -> str:
    """Load and return the System Prompt text for a given Agent name."""
    safe_name = validate_agent_name(agent_name)

    if prompts_dir is None and use_cache:
        return _read_default_prompt_cached(safe_name)

    path = _resolve_prompt_path(safe_name, prompts_dir=prompts_dir)
    if not path.is_file():
        raise PromptNotFoundError(
            f"System prompt for agent '{safe_name}' was not found at '{path.name}'."
        )
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        raise PromptNotFoundError(f"System prompt file '{path.name}' is empty.")
    return content


def list_available_prompts(prompts_dir: Path | None = None) -> list[str]:
    """Return sorted list of agent names that have .txt prompt files."""
    base_dir = (prompts_dir or PROMPTS_DIR).resolve()
    if not base_dir.is_dir():
        return []
    return sorted(p.stem for p in base_dir.glob("*.txt") if p.is_file())


def validate_prompt_file(
    agent_name: str,
    *,
    prompts_dir: Path | None = None,
) -> PromptValidationResult:
    """Validate that a prompt file exists, is non-empty, and includes required sections."""
    safe_name = validate_agent_name(agent_name)
    path = _resolve_prompt_path(safe_name, prompts_dir=prompts_dir)

    if not path.is_file():
        return PromptValidationResult(
            agent_name=safe_name,
            file_path=path,
            exists=False,
            is_valid=False,
            missing_requirements=["file_missing"],
        )

    content = path.read_text(encoding="utf-8").strip()
    if not content:
        return PromptValidationResult(
            agent_name=safe_name,
            file_path=path,
            exists=True,
            is_valid=False,
            missing_requirements=["empty_content"],
        )

    lowered = content.lower()
    missing: list[str] = []

    if safe_name not in lowered:
        missing.append("agent_name")

    for requirement_name, markers in _REQUIRED_MARKERS.items():
        if not any(marker in lowered for marker in markers):
            missing.append(requirement_name)

    return PromptValidationResult(
        agent_name=safe_name,
        file_path=path,
        exists=True,
        is_valid=len(missing) == 0,
        missing_requirements=missing,
    )


def validate_all_prompts(
    *,
    prompts_dir: Path | None = None,
    raise_on_error: bool = False,
) -> list[PromptValidationResult]:
    """Validate all seven required Agent System Prompt files."""
    results = [
        validate_prompt_file(name, prompts_dir=prompts_dir)
        for name in AGENT_PROMPT_NAMES
    ]

    invalid = [r for r in results if not r.is_valid]
    if invalid and raise_on_error:
        details = "; ".join(
            f"{r.agent_name} (missing: {', '.join(r.missing_requirements)})"
            for r in invalid
        )
        raise PromptValidationError(f"System prompt validation failed: {details}")

    return results
