"""Per-agent isolated API key, provider, model, and budget configuration manager."""

from dataclasses import dataclass
import hashlib
import os
from typing import Any

from pydantic import SecretStr

from app.core.config import DEFAULT_PROVIDER_BASE_URLS, Settings, get_settings
from app.core.exceptions import LLMConfigurationError

ALL_AI_AGENTS: tuple[str, ...] = (
    "perception",
    "visual_design",
    "usability",
    "accessibility",
    "ux_heuristics",
    "content_architecture",
    "recommendation",
)

DEFAULT_AGENT_INPUT_BUDGETS: dict[str, int] = {
    "perception": 1800,
    "visual_design": 1200,
    "usability": 1200,
    "accessibility": 1200,
    "ux_heuristics": 1300,
    "content_architecture": 1200,
    "recommendation": 1600,
}

DEFAULT_AGENT_OUTPUT_BUDGETS: dict[str, int] = {
    "perception": 2000,
    "visual_design": 1600,
    "usability": 1600,
    "accessibility": 1600,
    "ux_heuristics": 2200,
    "content_architecture": 1600,
    "recommendation": 1800,
}


def compute_key_fingerprint(raw_key: str) -> str:
    """Return a non-reversible SHA-256 prefix identifying an API key without exposing it."""
    cleaned = (raw_key or "").strip()
    if not cleaned:
        return "unconfigured"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True, slots=True)
class AgentCredentialConfig:
    """Resolved, isolated runtime credentials & budgets for exactly one AI agent."""

    agent_name: str
    provider: str
    _api_key: SecretStr
    base_url: str
    model: str
    max_input_tokens: int
    max_output_tokens: int
    max_concurrent_requests: int
    has_dedicated_key: bool
    key_fingerprint: str

    def get_api_key(self) -> str:
        """Return raw API key string strictly when constructing that agent's SDK client."""
        return self._api_key.get_secret_value().strip()

    def is_configured(self) -> bool:
        """Return True if minimum required credentials exist for this agent."""
        has_url = bool(self.base_url) or self.provider.lower() == "openai"
        return bool(self.provider and self.get_api_key() and self.model and has_url)

    def to_public_status(self) -> dict[str, Any]:
        """Return secret-safe public status metadata for dashboard monitoring."""
        configured = self.is_configured()
        return {
            "agent_name": self.agent_name,
            "provider": self.provider or "unconfigured",
            "model": self.model or "unconfigured",
            "api_key_configured": configured,
            "has_dedicated_key": self.has_dedicated_key,
            "key_group": self.key_fingerprint,
            "input_token_budget": self.max_input_tokens,
            "output_token_budget": self.max_output_tokens,
            "connection_status": "configured" if configured else "unconfigured",
        }


class ScopedAgentCredentialAccessor:
    """Strictly scopes credential access to one single agent name."""

    def __init__(self, agent_name: str, manager: "AgentCredentialManager") -> None:
        self._agent_name = agent_name
        self._manager = manager

    def get(self, requested_agent: str | None = None) -> AgentCredentialConfig:
        if requested_agent is not None and requested_agent != self._agent_name:
            raise LLMConfigurationError(
                f"Access denied: agent '{self._agent_name}' cannot access credentials of '{requested_agent}'."
            )
        return self._manager.get_agent_config(self._agent_name)


class AgentCredentialManager:
    """Resolves isolated API credentials, providers, models, and token budgets per agent."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @staticmethod
    def _env_or_override(
        override: dict[str, Any],
        env_prefix: str,
        field: str,
        env_suffix: str,
        default: str,
        *,
        allow_env: bool = True,
    ) -> str:
        if field in override and override[field] is not None:
            raw = override[field]
            val = raw.get_secret_value() if isinstance(raw, SecretStr) else str(raw)
            if val.strip():
                return val.strip()
        if allow_env:
            env_val = os.getenv(f"{env_prefix}_{env_suffix}", "").strip()
            if env_val:
                return env_val
        return default

    def _allow_env_agent_overrides(self) -> bool:
        """Allow .env per-agent vars unless caller built Settings with explicit non-env key/model overrides."""
        env_key = os.getenv("LLM_API_KEY", "").strip()
        if not env_key and os.getenv("LLM_PROVIDER", "").strip().lower() == "groq":
            env_key = os.getenv("GROQ_API_KEY", "").strip()
        env_model = os.getenv("LLM_MODEL", "").strip()
        if env_key and self._settings.get_llm_api_key() != env_key:
            return False
        if env_model and self._settings.llm_model.strip() != env_model:
            return False
        return True

    def get_agent_config(self, agent_name: str) -> AgentCredentialConfig:
        """Resolve isolated credential configuration exclusively for `agent_name`."""
        cleaned = (agent_name or "").strip().lower()
        if not cleaned:
            raise LLMConfigurationError("Agent name is required for credential resolution.")

        prefix = cleaned.upper()
        override = dict((self._settings.agent_configs or {}).get(cleaned) or {})
        allow_env = self._allow_env_agent_overrides()

        dedicated_raw = ""
        if "api_key" in override and override["api_key"] is not None:
            raw_val = override["api_key"]
            dedicated_raw = (
                raw_val.get_secret_value() if isinstance(raw_val, SecretStr) else str(raw_val)
            ).strip()
        if not dedicated_raw and allow_env:
            dedicated_raw = os.getenv(f"{prefix}_API_KEY", "").strip()

        has_dedicated = bool(dedicated_raw)
        effective_key = dedicated_raw or self._settings.get_llm_api_key()

        provider = self._env_or_override(
            override, prefix, "provider", "PROVIDER", self._settings.llm_provider, allow_env=allow_env
        )
        base_url = self._env_or_override(
            override,
            prefix,
            "base_url",
            "BASE_URL",
            self._settings.resolve_llm_base_url()
            or DEFAULT_PROVIDER_BASE_URLS.get(provider.strip().lower(), ""),
            allow_env=allow_env,
        ).rstrip("/")
        model = self._env_or_override(
            override, prefix, "model", "MODEL", self._settings.llm_model, allow_env=allow_env
        )

        default_in = DEFAULT_AGENT_INPUT_BUDGETS.get(cleaned, 1400)
        default_out = min(
            self._settings.llm_max_tokens,
            DEFAULT_AGENT_OUTPUT_BUDGETS.get(cleaned, self._settings.llm_max_tokens),
        )

        max_in_raw = self._env_or_override(
            override, prefix, "max_input_tokens", "INPUT_TOKEN_BUDGET", str(default_in), allow_env=allow_env
        )
        max_out_raw = self._env_or_override(
            override, prefix, "max_output_tokens", "MAX_TOKENS", str(default_out), allow_env=allow_env
        )
        max_conc_raw = self._env_or_override(
            override,
            prefix,
            "max_concurrent_requests",
            "MAX_CONCURRENT",
            str(self._settings.llm_max_concurrent_per_key),
            allow_env=allow_env,
        )

        try:
            max_in = max(256, int(max_in_raw))
            max_out = max(128, int(max_out_raw))
            max_conc = max(1, int(max_conc_raw))
        except ValueError as exc:
            raise LLMConfigurationError(
                f"Numeric budget override for agent '{cleaned}' must be a valid integer."
            ) from exc

        return AgentCredentialConfig(
            agent_name=cleaned,
            provider=provider,
            _api_key=SecretStr(effective_key),
            base_url=base_url,
            model=model,
            max_input_tokens=max_in,
            max_output_tokens=max_out,
            max_concurrent_requests=max_conc,
            has_dedicated_key=has_dedicated,
            key_fingerprint=compute_key_fingerprint(effective_key),
        )

    def get_scoped_accessor(self, agent_name: str) -> ScopedAgentCredentialAccessor:
        """Create an accessor restricted strictly to one agent's credentials."""
        return ScopedAgentCredentialAccessor(agent_name, self)

    def get_public_statuses(self) -> list[dict[str, Any]]:
        """Return secret-safe configuration status for all 7 AI agents."""
        return [self.get_agent_config(name).to_public_status() for name in ALL_AI_AGENTS]
