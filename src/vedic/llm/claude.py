"""Claude through the Anthropic SDK. Only vedic.llm may import anthropic.

The key comes from settings (VEDIC_ANTHROPIC_API_KEY) and is passed explicitly, together with
the base URL. Given a key, the SDK reads no credential from the environment, so a stray
ANTHROPIC_API_KEY in the shell is never used. The SDK's own retries are off: retry.py decides.
"""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator, Sequence
from typing import Any

import anthropic
from anthropic.lib.streaming import AsyncMessageStream
from anthropic.types import CitationContentBlockLocation, Message
from pydantic import BaseModel, ConfigDict

from vedic.core.config import Settings
from vedic.llm.citations import Document
from vedic.llm.errors import BadOutput, GatewayError
from vedic.llm.retry import Failure

BASE_URL = "https://api.anthropic.com"


class RawCitation(BaseModel):
    """A citation as the API gives it: the document by its position in the request."""

    model_config = ConfigDict(frozen=True)

    document_index: int
    start_block_index: int
    end_block_index: int  # exclusive
    cited_text: str


class RawSegment(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    citations: list[RawCitation] = []


class ClaudeResult(BaseModel):
    """What one call returned. A recording holds exactly this."""

    model_config = ConfigDict(frozen=True)

    text: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int
    thinking_tokens: int | None = None
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    request_id: str | None = None
    segments: list[RawSegment] = []  # the text blocks of the reply, each with its citations


# The 5-minute cache. In a batch, hits are best effort (30 to 98 percent, the provider's
# batch page). The 1-hour cache writes at twice the input price, so it loses money at a low
# hit rate, and the ledger prices only 5-minute writes.
EPHEMERAL: dict[str, str] = {"type": "ephemeral"}
# Above this many output tokens a call streams (the provider's advice for long replies), and
# its client waits up to LONG_REPLY_TIMEOUT_S between two events.
LONG_REPLY_TOKENS = 16_000
LONG_REPLY_TIMEOUT_S = 600.0


def make_client(settings: Settings, timeout_s: float) -> anthropic.AsyncAnthropic:
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
    if not key:
        raise GatewayError("VEDIC_ANTHROPIC_API_KEY is empty. Check with: uv run poe doctor")
    return anthropic.AsyncAnthropic(
        api_key=key, base_url=BASE_URL, max_retries=0, timeout=timeout_s
    )


def build_request(
    *,
    model_id: str,
    max_tokens: int,
    effort: str | None,
    system: str,
    user: str,
    schema: type[BaseModel] | None,
    documents: Sequence[Document] = (),
    thinking: dict[str, str] | None = None,
    shared: str = "",
) -> dict[str, Any]:
    """The request as plain data. The recording key is a hash of it.

    Without documents the user turn is the plain text, as in version 0, so the keys of
    existing recordings stay the same. With documents, the passages come first and the
    question last.
    """
    if documents and schema is not None:
        raise GatewayError("the API does not allow citations together with a JSON schema")
    content: str | list[dict[str, Any]] = user
    if documents:
        content = [doc.as_request_block() for doc in documents]
        content.append({"type": "text", "text": user})
    # The shared text is the same in every request of a batch, such as a topic list. It opens
    # the user turn and carries the one cache mark, so the prompt file and the shared text are
    # read from the cache together. Without it, the mark sits after the prompt file.
    fixed: dict[str, Any] = {"type": "text", "text": system}
    if shared:
        rest = content if isinstance(content, list) else [{"type": "text", "text": user}]
        content = [{"type": "text", "text": shared, "cache_control": EPHEMERAL}, *rest]
    else:
        fixed["cache_control"] = EPHEMERAL
    output_config: dict[str, Any] = {}
    if effort is not None:
        output_config["effort"] = effort
    if schema is not None:
        output_config["format"] = {
            "type": "json_schema",
            "schema": anthropic.transform_schema(schema),
        }
    # The prompt file is the fixed part, so the cache breakpoint sits right after it. A prompt
    # under the model's minimum (512 tokens for the 5.5 models) is simply not cached, at no
    # cost. Top-level automatic caching would cache the changing question as well.
    request: dict[str, Any] = {
        "model": model_id,
        "max_tokens": max_tokens,
        "system": [fixed],
        "messages": [{"role": "user", "content": content}],
    }
    if output_config:
        request["output_config"] = output_config
    if thinking is not None:
        request["thinking"] = thinking
    return request


def raw_citation(citation: object) -> RawCitation:
    """Only block citations can come back, because only custom-content documents are sent."""
    if not isinstance(citation, CitationContentBlockLocation):
        raise BadOutput(f"unexpected citation type {getattr(citation, 'type', '?')!r}")
    return RawCitation(
        document_index=citation.document_index,
        start_block_index=citation.start_block_index,
        end_block_index=citation.end_block_index,
        cited_text=citation.cited_text,
    )


def result_from_message(message: Message) -> ClaudeResult:
    usage = message.usage
    details = usage.output_tokens_details
    segments = [
        RawSegment(text=block.text, citations=[raw_citation(c) for c in block.citations or []])
        for block in message.content
        if block.type == "text"
    ]
    return ClaudeResult(
        text="".join(segment.text for segment in segments),
        stop_reason=message.stop_reason,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        thinking_tokens=details.thinking_tokens if details is not None else None,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
        request_id=getattr(message, "_request_id", None),
        segments=segments,
    )


def timeout_for(max_tokens: int, timeout_s: float) -> float:
    """The client's timeout. A long reply streams, and the timeout counts between two events,
    so it only has to outlast a long stretch of thinking with no text."""
    return max(timeout_s, LONG_REPLY_TIMEOUT_S) if max_tokens > LONG_REPLY_TOKENS else timeout_s


async def send(client: anthropic.AsyncAnthropic, request: dict[str, Any]) -> ClaudeResult:
    """One call. A reply that may run past LONG_REPLY_TOKENS goes by streaming and is read
    whole at its end: the same request and the same message, without the HTTP timeout that a
    plain request of many minutes meets."""
    params: dict[str, Any] = {
        "model": request["model"],
        "max_tokens": request["max_tokens"],
        "system": request["system"],
        "messages": request["messages"],
        "output_config": request.get("output_config", anthropic.omit),
        "thinking": request.get("thinking", anthropic.omit),
    }
    if request["max_tokens"] > LONG_REPLY_TOKENS:
        async with client.messages.stream(**params) as live:
            message = await live.get_final_message()
    else:
        message = await client.messages.create(**params)
    return result_from_message(message)


async def open_stream(
    client: anthropic.AsyncAnthropic, request: dict[str, Any]
) -> AsyncMessageStream:
    """Send the request and return the open stream. An HTTP error such as 429 or 529 is
    raised here, before any event, so this step can be retried safely."""
    manager = client.messages.stream(
        model=request["model"],
        max_tokens=request["max_tokens"],
        system=request["system"],
        messages=request["messages"],
        output_config=request.get("output_config", anthropic.omit),
        thinking=request.get("thinking", anthropic.omit),
    )
    return await manager.__aenter__()


async def stream_pieces(live: AsyncIterable[Any]) -> AsyncIterator[tuple[int, str | RawCitation]]:
    """The reply as it comes: (text segment number, a piece of text or a citation).

    `live` is the SDK's message stream. Only its raw events are read: content_block_start
    and content_block_delta. Text segments are the reply's text blocks, numbered from 0 in
    order. Thinking blocks and the SDK's helper events are skipped.
    """
    numbers: dict[int, int] = {}  # content block index -> text segment number
    async for event in live:
        if event.type == "content_block_start" and event.content_block.type == "text":
            numbers[event.index] = len(numbers)
        elif event.type == "content_block_delta" and event.index in numbers:
            if event.delta.type == "text_delta":
                yield numbers[event.index], event.delta.text
            elif event.delta.type == "citations_delta":
                yield numbers[event.index], raw_citation(event.delta.citation)


def _retry_after_s(error: anthropic.APIStatusError) -> float | None:
    value = error.response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def classify(error: Exception) -> Failure | None:
    """Sort an Anthropic SDK error. Overloaded is HTTP 529."""
    if isinstance(error, anthropic.APITimeoutError):  # before APIConnectionError, its parent
        return Failure("timeout", "APITimeoutError")
    if isinstance(error, anthropic.RateLimitError):
        return Failure("rate_limit", "RateLimitError 429", _retry_after_s(error))
    if isinstance(error, anthropic.OverloadedError):
        return Failure("overloaded", f"OverloadedError {error.status_code}")
    if isinstance(error, anthropic.APIStatusError):
        return Failure("error", f"{type(error).__name__} {error.status_code}")
    if isinstance(error, anthropic.APIConnectionError):  # no reply at all: asked again
        return Failure("error", type(error).__name__, dropped=True)
    return None
