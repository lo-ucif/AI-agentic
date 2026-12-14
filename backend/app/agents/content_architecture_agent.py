"""Content and Information Architecture specialist agent."""

from app.agents.base_agent import BaseAgent


class ContentArchitectureAgent(BaseAgent):
    """Analyzes content clarity, text hierarchy, labels, grouping, and information organization."""

    agent_name: str = "content_architecture"
    prompt_name: str = "content_architecture_prompt"
