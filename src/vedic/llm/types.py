"""Provider-neutral requests and results. Adapters translate these to and from each SDK."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

StopReason = Literal["end", "max_tokens", "refusal", "other"]
Purpose = Literal["query", "document"]


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    estimated: bool = False  # True when the provider did not report the count


@dataclass(frozen=True, slots=True)
class TextRequest:
    model_id: str
    system: str
    user: str
    max_tokens: int
    effort: str | None = None
    schema: Mapping[str, Any] | None = None  # JSON Schema of the reply, if structured
    options: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Generation:
    text: str
    stop_reason: StopReason
    usage: Usage
    served_model_id: str  # may differ from the request when a provider fallback ran
    provider_request_id: str | None = None
    parsed: Any = None  # the decoded JSON when a schema was given


@dataclass(frozen=True, slots=True)
class EmbedRequest:
    model_id: str
    texts: Sequence[str]
    dim: int


@dataclass(frozen=True, slots=True)
class Embeddings:
    vectors: list[list[float]]
    usage: Usage


@dataclass(frozen=True, slots=True)
class CallRecord:
    """One row of ``ops.llm_calls``. Holds counts and money, never text."""

    role: str
    provider: str
    model: str  # the name in config/models.yaml
    model_id: str  # the provider's id that served the call
    status: str  # ok, max_tokens, refusal, error
    usage: Usage
    cost_usd: float
    latency_ms: int
    request_id: str | None = None
    prompt: str | None = None  # such as "write/v1"
    items: int = 1  # texts in an embedding call
    error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
