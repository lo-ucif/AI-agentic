"""Accessibility specialist agent."""

from app.agents.base_agent import BaseAgent


class AccessibilityAgent(BaseAgent):
    """Evaluates text readability, contrast cues, labels, keyboard/focus cues, and WCAG barriers."""

    agent_name: str = "accessibility"
    prompt_name: str = "accessibility_prompt"
