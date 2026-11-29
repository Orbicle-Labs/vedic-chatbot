"""The model gateway, version 0. Every model call in the project goes through here.

    reply = await complete("understand", ("understand", 1), user_text)
    parsed = await complete_structured("select", ("select", 1), user_text, SelectOut)
    vectors = await embed(texts, dim=1536)

Every attempt writes one line to the call log, with tokens, cost, stop reason and time.
The daily cap is checked before every attempt. Tests run in replay mode and never pay.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

from vedic.core.config import get_settings
from vedic.llm import claude, cost, gemini, ledger, recording
from vedic.llm.config import ClaudeModel, Role, model_book
from vedic.llm.errors import (
    BadOutput,
    GatewayError,
    Refused,
    SpendCapReached,
    Truncated,
)
from vedic.llm.ledger import CallRecord, Status
from vedic.llm.prompts import Prompt, PromptRef, load_prompt
from vedic.llm.recording import Mode
from vedic.llm.retry import Failure, with_retries

log = structlog.get_logger("vedic.llm")

CLAUDE_TIMEOUT_S = 60.0
EMBED_TIMEOUT_S = 30.0
MAX_TEXTS_PER_EMBED = 100
MIN_EMBED_DIM = 128

_STOP_STATUS: dict[str | None, Status] = {
    "end_turn": "ok",
    "stop_sequence": "ok",
    "refusal": "refused",
    "max_tokens": "truncated",
    "model_context_window_exceeded": "truncated",
}


class Usage(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_tokens: int
    output_tokens: int
    thinking_tokens: int | None = None
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class Reply(BaseModel):
    """One finished Claude call. Only a reply that ended normally is ever returned."""

    model_config = ConfigDict(frozen=True)

    call_id: str
    role: str
    model: str
    prompt: str
    prompt_sha: str
    text: str
    stop_reason: str | None
    usage: Usage
    cost_usd: float
    cost_complete: bool
    duration_ms: int
    attempts: int
    mode: Mode


@dataclass(frozen=True)
class Structured[M: BaseModel]:
    value: M
    reply: Reply


class Embeddings(BaseModel):
    """One vector per text, in the order of the texts."""

    model_config = ConfigDict(frozen=True)

    call_id: str
    model: str
    dim: int
    vectors: list[list[float]]
    input_tokens: int | None
    cost_usd: float
    cost_complete: bool
    duration_ms: int
    attempts: int
    mode: Mode


@dataclass(frozen=True)
class ClaudeCall:
    """Everything a Claude call is made of, before it is sent."""

    role: Role
    model: ClaudeModel
    prompt: Prompt
    request: dict[str, Any]

    @property
    def key(self) -> str:
        return recording.request_key({"provider": "anthropic", **self.request})


def claude_call(
    role: str, prompt: PromptRef | tuple[str, int], user: str, schema: type[BaseModel] | None
) -> ClaudeCall:
    book = model_book()
    spec = book.role(role)
    if spec.batch:
        raise GatewayError(f"role {role!r} is batch only. The batch interface comes in task D1.1")
    if spec.max_tokens is None:
        raise GatewayError(f"role {role!r} has no max_tokens in config/models.yaml")
    model = book.claude_model(spec)
    loaded = load_prompt(prompt)
    request = claude.build_request(
        model_id=model.id,
        max_tokens=spec.max_tokens,
        effort=spec.effort,
        system=loaded.text,
        user=user,
        schema=schema,
    )
    return ClaudeCall(role=spec, model=model, prompt=loaded, request=request)


def embedding_request(texts: Sequence[str], dim: int) -> dict[str, Any]:
    model = model_book().embedding
    items = list(texts)
    if not items or len(items) > MAX_TEXTS_PER_EMBED:
        raise GatewayError(f"embed takes 1 to {MAX_TEXTS_PER_EMBED} texts, got {len(items)}")
    if any(not text.strip() for text in items):
        raise GatewayError("embed cannot take an empty text")
    # The Gemini API truncates a long input without saying so, and takes no auto_truncate
    # (that is Vertex only). So the gateway refuses it first. One token per character is a
    # bound that our texts stay under; session B's pilot measures the real ratio.
    longest = max(len(text) for text in items)
    if longest > model.max_input_tokens:
        raise GatewayError(
            f"a text of {longest} characters may pass the model's limit of "
            f"{model.max_input_tokens} tokens, and Gemini would cut it without saying so"
        )
    if not MIN_EMBED_DIM <= dim <= model.full_dim:
        raise GatewayError(f"dim must be {MIN_EMBED_DIM} to {model.full_dim}, got {dim}")
    return {"provider": "google", "model": model.id, "texts": items, "dim": dim}


def _new_call_id() -> str:
    return uuid.uuid4().hex[:16]


def _write(base: dict[str, Any], attempt: int, status: Status, **fields: Any) -> None:
    at = ledger.now_utc()
    record = CallRecord(
        ts=at.isoformat(timespec="milliseconds"),
        day=at.date().isoformat(),
        attempt=attempt,
        status=status,
        **base,
        **fields,
    )
    ledger.append(record)
    log.info(
        "llm_call",
        call_id=record.call_id,
        attempt=attempt,
        status=status,
        model=record.model,
        role=record.role,
        cost_usd=round(record.cost_usd, 6),
        duration_ms=record.duration_ms,
    )


def _cap_check(base: dict[str, Any], worst_usd: float) -> Callable[[int], None]:
    cap = model_book().daily_cap_usd

    def check(attempt: int) -> None:
        spent = ledger.spent_on(ledger.now_utc().date().isoformat())
        if spent + worst_usd > cap:
            _write(base, attempt, "cap_refused", error="SpendCapReached")
            raise SpendCapReached(
                f"today's spend ${spent:.4f} plus this call's worst case ${worst_usd:.4f} "
                f"passes the daily cap of ${cap:.2f} in config/app.yaml"
            )

    return check


def _failure_logger(base: dict[str, Any]) -> Callable[[int, Failure, int], None]:
    def log_failure(attempt: int, failure: Failure, took_ms: int) -> None:
        _write(base, attempt, failure.status, duration_ms=took_ms, error=failure.detail)

    return log_failure


async def _complete(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    schema: type[BaseModel] | None,
    timeout_s: float,
) -> Reply:
    call = claude_call(role, prompt, user, schema)
    mode = recording.current_mode()
    call_id = _new_call_id()
    base: dict[str, Any] = {
        "call_id": call_id,
        "provider": "anthropic",
        "model": call.model.id,
        "role": role,
        "prompt": call.prompt.ref.label,
        "prompt_sha": call.prompt.sha,
    }

    if mode == "replay":
        result = claude.ClaudeResult.model_validate(recording.load(call.key))
        attempt, took_ms = 1, 0
    else:
        max_tokens = call.request["max_tokens"]
        worst = cost.claude_worst_case(
            call.model, prompt_chars=len(call.prompt.text) + len(user), max_tokens=max_tokens
        )
        client = claude.make_client(get_settings(), timeout_s)
        try:
            done = await with_retries(
                lambda: claude.send(client, call.request),
                classify=claude.classify,
                before_attempt=_cap_check(base, worst),
                log_failure=_failure_logger(base),
            )
        finally:
            await client.close()
        result, attempt, took_ms = done.value, done.attempt, done.duration_ms
        if mode == "record":
            recording.save(call.key, result.model_dump())

    usd, complete = cost.claude_cost(
        call.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cache_read_tokens=result.cache_read_tokens,
        cache_write_tokens=result.cache_write_tokens,
    )
    status = _STOP_STATUS.get(result.stop_reason, "error")
    if mode != "replay":
        _write(
            base,
            attempt,
            status,
            stop_reason=result.stop_reason,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            thinking_tokens=result.thinking_tokens,
            cache_read_tokens=result.cache_read_tokens,
            cache_write_tokens=result.cache_write_tokens,
            cost_usd=usd,
            cost_complete=complete,
            duration_ms=took_ms,
            request_id=result.request_id,
        )
    if status == "refused":
        raise Refused(f"call {call_id}: the model declined to answer")
    if status == "truncated":
        raise Truncated(f"call {call_id}: the reply was cut off ({result.stop_reason})")
    if status != "ok":
        raise GatewayError(f"call {call_id}: unexpected stop reason {result.stop_reason!r}")
    return Reply(
        call_id=call_id,
        role=role,
        model=call.model.id,
        prompt=call.prompt.ref.label,
        prompt_sha=call.prompt.sha,
        text=result.text,
        stop_reason=result.stop_reason,
        usage=Usage(
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            thinking_tokens=result.thinking_tokens,
            cache_read_tokens=result.cache_read_tokens,
            cache_write_tokens=result.cache_write_tokens,
        ),
        cost_usd=usd,
        cost_complete=complete,
        duration_ms=took_ms,
        attempts=attempt,
        mode=mode,
    )


async def complete(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    *,
    timeout_s: float = CLAUDE_TIMEOUT_S,
) -> Reply:
    """Ask Claude for the role in config/models.yaml, with the prompt file as the fixed part
    and `user` as the changing part. Raises Refused or Truncated instead of a partial reply."""
    return await _complete(role, prompt, user, None, timeout_s)


async def complete_structured[M: BaseModel](
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    schema: type[M],
    *,
    timeout_s: float = CLAUDE_TIMEOUT_S,
) -> Structured[M]:
    """As complete, with the reply held to the JSON schema of `schema` and parsed into it."""
    reply = await _complete(role, prompt, user, schema, timeout_s)
    try:
        value = schema.model_validate_json(reply.text)
    except ValidationError as error:
        raise BadOutput(f"call {reply.call_id}: reply does not fit {schema.__name__}") from error
    return Structured(value=value, reply=reply)


async def embed(
    texts: Sequence[str], *, dim: int, timeout_s: float = EMBED_TIMEOUT_S
) -> Embeddings:
    """One vector of size `dim` per text, in order. The caller adds any task prefix."""
    request = embedding_request(texts, dim)
    model = model_book().embedding
    items: list[str] = request["texts"]
    key = recording.request_key(request)
    mode = recording.current_mode()
    call_id = _new_call_id()
    base: dict[str, Any] = {
        "call_id": call_id,
        "provider": "google",
        "model": model.id,
        "items": len(items),
    }
    chars = sum(len(text) for text in items)

    if mode == "replay":
        result = gemini.EmbedResult.model_validate(recording.load(key))
        attempt, took_ms = 1, 0
    else:
        if not model_book().gemini_paid_tier:
            raise GatewayError(
                "live Gemini calls are off until the lead confirms a paid tier: "
                "providers.gemini_paid_tier in config/app.yaml (issue #12)"
            )
        worst = cost.embedding_worst_case(model, chars=chars)
        client = gemini.make_client(get_settings(), timeout_s)
        try:
            done = await with_retries(
                lambda: gemini.send(client, model.id, items, dim),
                classify=gemini.classify,
                before_attempt=_cap_check(base, worst),
                log_failure=_failure_logger(base),
            )
        finally:
            await gemini.close(client)
        result, attempt, took_ms = done.value, done.attempt, done.duration_ms
        if mode == "record":
            recording.save(key, result.model_dump())

    # Without a reported token count, characters stand in as an upper bound.
    tokens_for_cost = result.input_tokens if result.input_tokens is not None else chars
    usd = cost.embedding_cost(model, input_tokens=tokens_for_cost)
    complete = result.input_tokens is not None
    shape_ok = len(result.vectors) == len(items) and all(len(v) == dim for v in result.vectors)
    if mode != "replay":
        _write(
            base,
            attempt,
            "ok" if shape_ok else "error",
            input_tokens=result.input_tokens or 0,
            cost_usd=usd,
            cost_complete=complete,
            duration_ms=took_ms,
            error=None if shape_ok else "WrongShape",
        )
    if not shape_ok:
        sizes = sorted({len(v) for v in result.vectors})
        raise GatewayError(
            f"call {call_id}: asked for {len(items)} vectors of size {dim}, "
            f"got {len(result.vectors)} of sizes {sizes}"
        )
    return Embeddings(
        call_id=call_id,
        model=model.id,
        dim=dim,
        vectors=result.vectors,
        input_tokens=result.input_tokens,
        cost_usd=usd,
        cost_complete=complete,
        duration_ms=took_ms,
        attempts=attempt,
        mode=mode,
    )
