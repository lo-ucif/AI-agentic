"""Unit tests for Phase 05 System Prompts loading and structural validation."""

from pathlib import Path

import pytest

from app.core.exceptions import (
    InvalidAgentNameError,
    PromptNotFoundError,
    PromptValidationError,
)
from app.prompts import (
    AGENT_PROMPT_NAMES,
    clear_prompt_cache,
    list_available_prompts,
    load_system_prompt,
    validate_all_prompts,
    validate_prompt_file,
)


@pytest.mark.parametrize("agent_name", AGENT_PROMPT_NAMES)
def test_load_each_agent_prompt(agent_name: str) -> None:
    """1 & 6. Verify each of the seven Agent System Prompts loads and is non-empty."""
    clear_prompt_cache()
    prompt = load_system_prompt(agent_name)

    assert isinstance(prompt, str)
    assert len(prompt.strip()) > 200
    assert agent_name in prompt.lower()


def test_all_seven_agents_have_independent_prompt_files() -> None:
    """7. Verify all seven required prompt files exist independently with distinct content."""
    available = list_available_prompts()
    assert set(AGENT_PROMPT_NAMES).issubset(set(available))
    assert len(AGENT_PROMPT_NAMES) == 7

    contents = [load_system_prompt(name) for name in AGENT_PROMPT_NAMES]
    assert len(set(contents)) == 7


def test_load_nonexistent_prompt_raises() -> None:
    """2. Verify loading a valid-format but missing agent prompt raises PromptNotFoundError."""
    with pytest.raises(PromptNotFoundError):
        load_system_prompt("nonexistent_agent")


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        "Perception",
        "layout-analysis",
        "123agent",
        "perception.txt",
        "agent!",
    ],
)
def test_invalid_agent_names_raise(bad_name: str) -> None:
    """4. Verify invalid agent identifiers are rejected with InvalidAgentNameError."""
    with pytest.raises(InvalidAgentNameError):
        load_system_prompt(bad_name)


@pytest.mark.parametrize(
    "traversal_name",
    [
        "../config",
        "..\\config",
        "sub/perception",
        "sub\\perception",
        "..",
        "perception\x00",
    ],
)
def test_path_traversal_protection(traversal_name: str) -> None:
    """5. Verify directory traversal attempts are blocked."""
    with pytest.raises(InvalidAgentNameError):
        load_system_prompt(traversal_name)


def test_validate_all_prompts_passes() -> None:
    """3. Verify structural validation passes for all seven production prompts."""
    reports = validate_all_prompts(raise_on_error=True)
    assert len(reports) == 7
    assert all(report.exists and report.is_valid for report in reports)
    assert all(report.missing_requirements == [] for report in reports)


def test_validate_prompt_file_detects_missing_and_incomplete(tmp_path: Path) -> None:
    """3. Verify prompt validator flags missing or incomplete prompt files."""
    incomplete = tmp_path / "perception.txt"
    incomplete.write_text("Just a short incomplete prompt.", encoding="utf-8")

    result = validate_prompt_file("perception", prompts_dir=tmp_path)
    assert result.exists is True
    assert result.is_valid is False
    assert "objective" in result.missing_requirements
    assert "json_output" in result.missing_requirements

    with pytest.raises(PromptValidationError):
        validate_all_prompts(prompts_dir=tmp_path, raise_on_error=True)


@pytest.mark.parametrize("agent_name", AGENT_PROMPT_NAMES)
def test_prompts_contain_json_evidence_severity_and_confidence_rules(agent_name: str) -> None:
    """8. Verify JSON output, evidence, severity, and confidence guidelines are present."""
    prompt = load_system_prompt(agent_name)
    lowered = prompt.lower()

    assert "valid json" in lowered
    assert "no markdown around json" in lowered
    assert "possible issue — insufficient evidence for confirmation." in lowered
    for severity in ("critical", "high", "medium", "low", "informational"):
        assert severity in lowered
    assert "0.90" in prompt and "0.75" in prompt and "0.50" in prompt


def test_domain_specific_prompt_rules() -> None:
    """Verify key domain requirements in specialized prompts."""
    heuristic_prompt = load_system_prompt("heuristic_evaluation")
    assert "Visibility of System Status" in heuristic_prompt
    assert "Help and Documentation" in heuristic_prompt

    a11y_prompt = load_system_prompt("accessibility")
    assert "WCAG" in a11y_prompt

    interaction_prompt = load_system_prompt("interaction_simulation")
    assert "Playwright" in interaction_prompt

    validation_prompt = load_system_prompt("validation")
    assert "duplicate_of" in validation_prompt
    assert "contradiction_with" in validation_prompt
