"""Per-API-key independent request queueing, exponential backoff, and telemetry tracking."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import random
import threading
import time
from typing import Any, TypeVar

from app.core.exceptions import (
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequestTooLargeError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass
class _KeyBucket:
    """Isolated concurrency, cooldown, and counter state for a single API key fingerprint."""

    key_fingerprint: str
    max_concurrent: int = 2
    semaphore: threading.Semaphore = field(init=False)
    cooldown_until: float = 0.0
    queue_depth: int = 0
    active_requests: int = 0
    request_count: int = 0
    http_429_count: int = 0
    http_413_count: int = 0
    retry_count: int = 0

    def __post_init__(self) -> None:
        self.semaphore = threading.Semaphore(max(1, self.max_concurrent))


@dataclass
class _AgentStats:
    """Per-agent token, latency, request, error, and budget utilization telemetry."""

    agent_name: str
    model: str = ""
    key_fingerprint: str = "unconfigured"
    has_dedicated_key: bool = False
    input_token_budget: int = 0
    output_token_budget: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    request_count: int = 0
    retry_count: int = 0
    http_429_count: int = 0
    http_413_count: int = 0
    total_latency_ms: float = 0.0
    status: str = "pending"
    connection_status: str = "configured"
    last_error: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def avg_latency_ms(self) -> float:
        if self.request_count == 0:
            return 0.0
        return round(self.total_latency_ms / self.request_count, 2)

    @property
    def budget_utilization_pct(self) -> float:
        total_budget = self.input_token_budget + self.output_token_budget
        if total_budget <= 0:
            return 0.0
        return round(min(100.0, (self.total_tokens / total_budget) * 100.0), 1)


class RateLimitManager:
    """Manages independent API key request queues, 429/413 policies, and telemetry."""

    def __init__(
        self,
        *,
        max_concurrent_per_key: int = 2,
        max_retries: int = 2,
        base_backoff_s: float = 0.35,
        max_backoff_s: float = 16.0,
    ) -> None:
        self._lock = threading.RLock()
        self._max_concurrent = max(1, max_concurrent_per_key)
        self._max_retries = max(0, max_retries)
        self._base_backoff_s = max(0.05, base_backoff_s)
        self._max_backoff_s = max(0.5, max_backoff_s)
        self._buckets: dict[str, _KeyBucket] = {}
        self._agent_stats: dict[str, _AgentStats] = {}
        self._rate_limit_events: list[dict[str, Any]] = []
        self._response_cache: dict[tuple[str, str, str], Any] = {}

    def _get_bucket(self, key_fingerprint: str, max_concurrent: int | None = None) -> _KeyBucket:
        with self._lock:
            bucket = self._buckets.get(key_fingerprint)
            if bucket is None:
                bucket = _KeyBucket(
                    key_fingerprint=key_fingerprint,
                    max_concurrent=max_concurrent or self._max_concurrent,
                )
                self._buckets[key_fingerprint] = bucket
            return bucket

    def register_agent(
        self,
        agent_name: str,
        *,
        model: str,
        key_fingerprint: str,
        has_dedicated_key: bool,
        input_token_budget: int,
        output_token_budget: int,
        connection_status: str = "configured",
    ) -> None:
        """Initialize or update telemetry metadata for an agent without exposing raw keys."""
        with self._lock:
            stats = self._agent_stats.get(agent_name)
            if stats is None:
                stats = _AgentStats(agent_name=agent_name)
                self._agent_stats[agent_name] = stats
            stats.model = model
            stats.key_fingerprint = key_fingerprint
            stats.has_dedicated_key = has_dedicated_key
            stats.input_token_budget = input_token_budget
            stats.output_token_budget = output_token_budget
            stats.connection_status = connection_status

    def lookup_cache(self, agent_name: str, model: str, payload_digest: str) -> Any | None:
        """Return cached identical response if present to avoid duplicate LLM calls."""
        with self._lock:
            return self._response_cache.get((agent_name, model, payload_digest))

    def store_cache(self, agent_name: str, model: str, payload_digest: str, result: Any) -> None:
        """Cache completion payload keyed by (agent_name, model, payload_digest)."""
        with self._lock:
            if len(self._response_cache) >= 256:
                self._response_cache.clear()
            self._response_cache[(agent_name, model, payload_digest)] = result

    def record_http_413(self, agent_name: str, key_fingerprint: str, message: str) -> None:
        """Record an HTTP 413 payload-too-large event for monitoring."""
        with self._lock:
            bucket = self._get_bucket(key_fingerprint)
            bucket.http_413_count += 1
            stats = self._agent_stats.setdefault(agent_name, _AgentStats(agent_name=agent_name))
            stats.http_413_count += 1
            stats.last_error = message
            self._rate_limit_events.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "agent": agent_name,
                    "key_group": key_fingerprint,
                    "status_code": 413,
                    "action": "context_shrink_requested",
                    "detail": message,
                }
            )

    def record_agent_status(
        self,
        agent_name: str,
        *,
        status: str,
        error: str | None = None,
    ) -> None:
        """Record agent execution lifecycle state cleanly."""
        with self._lock:
            stats = self._agent_stats.setdefault(agent_name, _AgentStats(agent_name=agent_name))
            stats.status = status
            if error is not None:
                stats.last_error = error

    def record_retry(self, agent_name: str, *, reason: str) -> None:
        with self._lock:
            stats = self._agent_stats.setdefault(agent_name, _AgentStats(agent_name=agent_name))
            stats.retry_count += 1
            stats.connection_status = "retrying"
            bucket = self._get_bucket(stats.key_fingerprint)
            bucket.retry_count += 1
            self._rate_limit_events.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "agent": agent_name,
                    "key_group": stats.key_fingerprint,
                    "status_code": 413 if "413" in reason else None,
                    "action": reason,
                    "detail": f"Retrying after {reason}.",
                }
            )

    def record_completion_usage(
        self,
        agent_name: str,
        *,
        input_tokens: int | None,
        output_tokens: int | None,
        latency_ms: float,
    ) -> None:
        with self._lock:
            stats = self._agent_stats.setdefault(agent_name, _AgentStats(agent_name=agent_name))
            stats.input_tokens += max(0, input_tokens or 0)
            stats.output_tokens += max(0, output_tokens or 0)
            stats.total_latency_ms += max(0.0, latency_ms)
            stats.connection_status = "connected"

    def execute(
        self,
        agent_name: str,
        key_fingerprint: str,
        call_fn: Callable[[], T],
        *,
        max_concurrent: int | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> T:
        """Execute an API request through the per-key queue with bounded 429 exponential backoff."""
        bucket = self._get_bucket(key_fingerprint, max_concurrent=max_concurrent)

        for attempt in range(self._max_retries + 1):
            # Respect active cooldown ONLY for this key fingerprint (independent keys proceed!)
            with self._lock:
                wait_for_cooldown = max(0.0, bucket.cooldown_until - time.monotonic())
                bucket.queue_depth += 1
            if wait_for_cooldown > 0:
                sleep_fn(min(wait_for_cooldown, self._max_backoff_s))

            with bucket.semaphore:
                with self._lock:
                    bucket.queue_depth = max(0, bucket.queue_depth - 1)
                    bucket.active_requests += 1
                    bucket.request_count += 1
                    stats = self._agent_stats.setdefault(
                        agent_name, _AgentStats(agent_name=agent_name, key_fingerprint=key_fingerprint)
                    )
                    stats.request_count += 1
                    stats.status = "running"

                try:
                    return call_fn()
                except LLMRequestTooLargeError as exc:
                    # 413 MUST NOT be retried blindly with identical payload; signal controller immediately.
                    self.record_http_413(agent_name, key_fingerprint, exc.message)
                    raise
                except LLMRateLimitError as exc:
                    backoff = max(
                        float(exc.retry_after or 0.0),
                        self._base_backoff_s * (2**attempt) + random.uniform(0.02, 0.15),
                    )
                    bounded_wait = min(backoff, self._max_backoff_s)
                    with self._lock:
                        bucket.http_429_count += 1
                        bucket.cooldown_until = max(
                            bucket.cooldown_until, time.monotonic() + bounded_wait
                        )
                        stats.http_429_count += 1
                        stats.last_error = exc.message
                        stats.connection_status = "rate_limited"
                        self._rate_limit_events.append(
                            {
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                                "agent": agent_name,
                                "key_group": key_fingerprint,
                                "status_code": 429,
                                "retry_after": exc.retry_after,
                                "backoff_s": round(bounded_wait, 3),
                                "attempt": attempt + 1,
                                "action": (
                                    "exponential_backoff"
                                    if attempt < self._max_retries
                                    else "rate_limit_exhausted"
                                ),
                            }
                        )
                    if attempt >= self._max_retries:
                        raise
                    with self._lock:
                        bucket.retry_count += 1
                        stats.retry_count += 1
                    logger.warning(
                        "HTTP 429 on key=%s agent=%s attempt=%d/%d backing_off=%.2fs",
                        key_fingerprint,
                        agent_name,
                        attempt + 1,
                        self._max_retries + 1,
                        bounded_wait,
                    )
                    sleep_fn(bounded_wait)
                except (LLMConnectionError, LLMTimeoutError, LLMProviderError) as exc:
                    if attempt >= self._max_retries or isinstance(exc, LLMProviderError):
                        with self._lock:
                            stats.last_error = exc.message
                            stats.connection_status = "error"
                        raise
                    wait_s = min(self._base_backoff_s * (2**attempt), self._max_backoff_s)
                    with self._lock:
                        bucket.retry_count += 1
                        stats.retry_count += 1
                    sleep_fn(wait_s)
                finally:
                    with self._lock:
                        bucket.active_requests = max(0, bucket.active_requests - 1)

        raise LLMRateLimitError("Rate limit retries exhausted.")

    def get_monitoring_snapshot(self) -> dict[str, Any]:
        """Return secret-safe telemetry snapshot for backend API and React dashboard."""
        with self._lock:
            agents_out: list[dict[str, Any]] = []
            total_in = 0
            total_out = 0
            total_reqs = 0
            total_429 = 0
            total_413 = 0
            total_retries = 0

            for name, st in sorted(self._agent_stats.items()):
                total_in += st.input_tokens
                total_out += st.output_tokens
                total_reqs += st.request_count
                total_429 += st.http_429_count
                total_413 += st.http_413_count
                total_retries += st.retry_count
                agents_out.append(
                    {
                        "agent_name": st.agent_name,
                        "model": st.model,
                        "key_group": st.key_fingerprint,
                        "has_dedicated_key": st.has_dedicated_key,
                        "connection_status": st.connection_status,
                        "execution_status": st.status,
                        "input_tokens": st.input_tokens,
                        "output_tokens": st.output_tokens,
                        "total_tokens": st.total_tokens,
                        "input_token_budget": st.input_token_budget,
                        "output_token_budget": st.output_token_budget,
                        "budget_utilization_pct": st.budget_utilization_pct,
                        "request_count": st.request_count,
                        "avg_execution_ms": st.avg_latency_ms,
                        "http_429_count": st.http_429_count,
                        "http_413_count": st.http_413_count,
                        "retry_count": st.retry_count,
                        "last_error": st.last_error,
                    }
                )

            queues = [
                {
                    "key_group": b.key_fingerprint,
                    "max_concurrent": b.max_concurrent,
                    "active_requests": b.active_requests,
                    "queue_depth": b.queue_depth,
                    "request_count": b.request_count,
                    "http_429_count": b.http_429_count,
                    "http_413_count": b.http_413_count,
                    "retry_count": b.retry_count,
                    "in_cooldown": b.cooldown_until > time.monotonic(),
                }
                for b in self._buckets.values()
            ]

            return {
                "agents": agents_out,
                "token_usage": {
                    "total_input_tokens": total_in,
                    "total_output_tokens": total_out,
                    "total_tokens": total_in + total_out,
                    "total_requests": total_reqs,
                },
                "rate_limits": {
                    "total_http_429": total_429,
                    "total_http_413": total_413,
                    "total_retries": total_retries,
                    "queues": queues,
                    "events": list(self._rate_limit_events[-25:]),
                },
            }
