"""UX Heuristics specialist agent evaluating Nielsen's 10 Usability Heuristics."""

from app.agents.base_agent import BaseAgent


class UXHeuristicsAgent(BaseAgent):
    """Evaluates graphical interfaces against Nielsen's 10 Usability Heuristics."""

    agent_name: str = "ux_heuristics"
    prompt_name: str = "ux_heuristics_prompt"
