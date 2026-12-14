"""Improvement Recommendation specialist agent."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.agents.base_agent import BaseAgent
from app.core.exceptions import AgentInputError
from app.schemas.perception import PerceptionInput, PerceptionResult
from app.schemas.specialist_agents import SpecialistAgentInput, SpecialistAgentResult


class RecommendationAgent(BaseAgent):
    """Consolidates, deduplicates, and prioritizes findings from upstream specialist agents."""

    agent_name: str = "recommendation"
    prompt_name: str = "recommendation_prompt"
    requires_screenshot_context: bool = False

    def consolidate(
        self,
        agent_results: Sequence[SpecialistAgentResult | dict[str, Any]],
        *,
        screenshot_context: SpecialistAgentInput | PerceptionInput | PerceptionResult | dict[str, Any] | None = None,
        image_path: Path | None = None,
        model: str | None = None,
        use_vision: bool | None = None,
    ) -> SpecialistAgentResult:
        """Consolidate findings from specialist agents into prioritized recommendations."""
        if not agent_results and screenshot_context is None:
            raise AgentInputError(
                "RecommendationAgent requires upstream agent results or screenshot context."
            )

        serialized_results: list[dict[str, Any]] = []
        for item in agent_results:
            if isinstance(item, SpecialistAgentResult):
                serialized_results.append(item.model_dump())
            elif isinstance(item, dict):
                serialized_results.append(item)
            else:
                raise AgentInputError("Each entry in agent_results must be a SpecialistAgentResult or dict.")

        base_input = self._coerce_input(screenshot_context, image_path=image_path)
        merged_extra = dict(base_input.extra_context or {})
        merged_extra["upstream_agent_results"] = serialized_results
        merged_input = base_input.model_copy(update={"extra_context": merged_extra})

        return self.run(
            merged_input,
            image_path=image_path,
            model=model,
            use_vision=use_vision,
        )

    def _coerce_input(
        self,
        agent_input: SpecialistAgentInput | PerceptionInput | PerceptionResult | dict[str, Any] | None,
        *,
        image_path: Path | None = None,
    ) -> SpecialistAgentInput:
        coerced = super()._coerce_input(agent_input, image_path=image_path)
        has_upstream = bool(
            coerced.extra_context
            and (
                "upstream_agent_results" in coerced.extra_context
                or "findings" in coerced.extra_context
            )
        )
        if not has_upstream and not coerced.has_screenshot_context() and image_path is None:
            raise AgentInputError(
                "RecommendationAgent requires upstream agent findings or screenshot context."
            )
        return coerced
