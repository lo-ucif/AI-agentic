"""Visual Design specialist agent."""

from app.agents.base_agent import BaseAgent


class VisualDesignAgent(BaseAgent):
    """Analyzes visual hierarchy, color consistency, typography, spacing, alignment, and balance."""

    agent_name: str = "visual_design"
    prompt_name: str = "visual_design_prompt"
