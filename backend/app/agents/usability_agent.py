"""Usability specialist agent."""

from app.agents.base_agent import BaseAgent


class UsabilityAgent(BaseAgent):
    """Evaluates ease of use, navigation clarity, flows, buttons, and task-level organization."""

    agent_name: str = "usability"
    prompt_name: str = "usability_prompt"
