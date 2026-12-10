"""The model gateway, version 0. Every model call in the project goes through here.

    reply = await complete("understand", ("understand", 1), user_text)
    parsed = await complete_structured("select", ("select", 1), user_text, SelectOut)
    cited = await complete("write_normal", ("write_normal", 1), question, documents=passages)
    async for event in stream("write_normal", ("write_normal", 1), question, documents=passages):
        ...
    vectors = await embed(texts, dim=1536)

Every attempt writes one line to the call log, with tokens, cost, stop reason and time.
The daily cap is checked before every attempt. Tests run in replay mode and never pay.
"""

from __future__ import annotations

import math
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any, Literal

import structlog
from pydantic import BaseModel, ConfigDict, ValidationError

from vedic.core.config import get_settings
from vedic.llm import claude, cost, gemini, holds, ledger, recording
from vedic.llm.citations import Citation, Document, Segment
from vedic.llm.config import ClaudeModel, Role, cap_now, model_book
from vedic.llm.errors import (
    BadOutput,
    GatewayError,
    ProviderError,
    Refused,
    SpendCapReached,
    Truncated,
)
from vedic.llm.ledger import CallRecord, Status
from vedic.llm.prompts import Prompt, PromptRef, load_prompt
from vedic.llm.recording import Mode
from vedic.llm.retry import BULK, Failure, elapsed_ms, with_retries

log = structlog.get_logger("vedic.llm")

CLAUDE_TIMEOUT_S = 60.0
BULK_TEXTS = 8  # an embed call with more texts than this waits out rate limits (retry.BULK)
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
    # The text in pieces, each with the passages it cites. Empty citations without documents.
    segments: tuple[Segment, ...] = ()


@dataclass(frozen=True)
class Structured[M: BaseModel]:
    value: M
    reply: Reply


class StreamEvent(BaseModel):
    """One event of `stream`: a piece of text, a citation, or the finished reply.

    `segment` numbers the text segments of the reply from 0. A citation belongs to the
    segment it carries, and supports that segment's text.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["text", "citation", "done"]
    segment: int = -1
    text: str = ""
    citation: Citation | None = None
    reply: Reply | None = None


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
    documents: tuple[Document, ...] = ()
    shared: str = ""  # text the same in every request of a batch, cached with the prompt

    @property
    def key(self) -> str:
        return recording.request_key({"provider": "anthropic", **self.request})


def claude_call(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    schema: type[BaseModel] | None,
    documents: Sequence[Document] = (),
    *,
    for_batch: bool = False,
    shared: str = "",
) -> ClaudeCall:
    """Everything one call is made of. A batch role is refused outside a batch; inside a
    batch every role is allowed, for example to run a test set at half price."""
    book = model_book()
    spec = book.role(role)
    if spec.batch and not for_batch:
        raise GatewayError(f"role {role!r} is batch only: use vedic.llm.batch.submit_batch")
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
        documents=documents,
        thinking=model.thinking_off if spec.no_thinking else None,
        shared=shared,
    )
    return ClaudeCall(
        role=spec,
        model=model,
        prompt=loaded,
        request=request,
        documents=tuple(documents),
        shared=shared,
    )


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


class CapGuard:
    """One call's place under the daily cap, attempt by attempt (rule 4, `vedic.llm.holds`).

    Before each attempt it takes a hold for the attempt's worst case, in one step with the
    check, so two callers can never both take the last room. When the attempt's outcome is in
    the call log the hold is released. An attempt that timed out or was cancelled may still be
    billed, so its hold is kept and counts for the rest of the day. Pass `before_attempt` and
    `log_failure` to `with_retries`, and call `settle` once the cost is logged."""

    def __init__(self, base: dict[str, Any], worst_usd: float) -> None:
        self._base = base
        self._worst = worst_usd
        self._held: dict[int, holds.Hold] = {}

    def before_attempt(self, attempt: int) -> None:
        # A visitor's question counts under the visitor's cap, which may be none (D-c, the
        # lead's words of 10 Dec). With none, the hold is still written and nothing is refused.
        cap = cap_now(model_book())
        role = str(self._base.get("role") or self._base.get("provider") or "")
        key = f"{self._base['call_id']}:{attempt}"
        taken = holds.take(key, self._worst, math.inf if cap is None else cap, role=role)
        if isinstance(taken, holds.NoRoom):
            _write(self._base, attempt, "cap_refused", error="SpendCapReached")
            raise SpendCapReached(
                f"today's spend ${taken.spent:.4f}, plus ${taken.held:.4f} held for calls in "
                f"flight or of unknown charge, plus ${taken.batches:.4f} held for batches not "
                f"yet fetched, plus this call's worst case ${self._worst:.4f} passes the daily "
                f"cap of ${taken.cap:.2f} in config/app.yaml"
            )
        self._held[attempt] = taken

    def log_failure(self, attempt: int, failure: Failure, took_ms: int) -> None:
        # A request that timed out or was cancelled may still be billed: its cost is unknown.
        unknown = failure.status == "timeout" or failure.detail == "Cancelled"
        _write(
            self._base,
            attempt,
            failure.status,
            duration_ms=took_ms,
            error=failure.detail,
            cost_complete=not unknown,
        )
        self.settle(attempt, unknown=failure.detail if unknown else None)

    def settle(self, attempt: int, *, unknown: str | None = None) -> None:
        """The attempt's outcome is in the call log. With `unknown`, its charge is not known
        (the reason, a class name): the hold stays. Asked twice, the second does nothing."""
        hold = self._held.pop(attempt, None)
        if hold is None:
            return
        if unknown:
            holds.keep(hold, unknown)
        else:
            holds.release(hold)


def _claude_base(call: ClaudeCall, call_id: str, retry_of: str | None = None) -> dict[str, Any]:
    base: dict[str, Any] = {
        "call_id": call_id,
        "provider": "anthropic",
        "model": call.model.id,
        "role": call.role.name,
        "prompt": call.prompt.ref.label,
        "prompt_sha": call.prompt.sha,
    }
    if retry_of is not None:
        base["retry_of"] = retry_of
    return base


def _thought_out(call: ClaudeCall, result: claude.ClaudeResult) -> bool:
    """A role that asked for no thinking ran to its output limit in thought and gave no text
    (r115, 4 Dec: 2,999 of 3,000 tokens). Asked once more, the reply is most likely whole."""
    return (
        call.role.no_thinking
        and result.stop_reason == "max_tokens"
        and not result.text
        and (result.thinking_tokens or 0) > 0
    )


def _claude_worst(call: ClaudeCall, user: str) -> float:
    chars = len(call.prompt.text) + len(call.shared) + len(user)
    chars += sum(len(block) for doc in call.documents for block in doc.blocks)
    max_tokens = call.request["max_tokens"]
    return cost.claude_worst_case(call.model, prompt_chars=chars, max_tokens=max_tokens)


UNFINISHED_MARGIN_TOKENS = 200  # output a stream may have made and not yet handed over


def _claude_bound(call: ClaudeCall, user: str, written_chars: int) -> float:
    """The most a stream that did not finish can have cost: its whole prompt, and as output the
    characters it had streamed (a character is never less than a token for our texts) plus a
    margin, and never more than the role's output limit. A role that thinks is counted at its
    whole limit: thinking is billed as output and is not among the streamed text.

    A no-thinking role on Sonnet 5.5 can still think now and then (`between_tools` turns off
    only up-front thinking; 2 of 162 `write_deep` calls on 4 Dec), so this bound can be low
    for such a stream, by at most its limit. It is kept: counting the whole limit would
    overstate every answer a visitor leaves (session D's read of bbfb050)."""
    chars = len(call.prompt.text) + len(call.shared) + len(user)
    chars += sum(len(block) for doc in call.documents for block in doc.blocks)
    limit = int(call.request["max_tokens"])
    output = min(limit, written_chars + UNFINISHED_MARGIN_TOKENS)
    if not call.role.no_thinking:
        output = limit
    return cost.claude_worst_case(call.model, prompt_chars=chars, max_tokens=output)


def _citation(raw: claude.RawCitation, documents: Sequence[Document]) -> Citation:
    """Map the API's document position back to our passage ID, and check the block range."""
    if not 0 <= raw.document_index < len(documents):
        raise BadOutput(
            f"a citation names document {raw.document_index}, but {len(documents)} were sent"
        )
    doc = documents[raw.document_index]
    if not 0 <= raw.start_block_index < raw.end_block_index <= len(doc.blocks):
        raise BadOutput(
            f"a citation names blocks {raw.start_block_index} to {raw.end_block_index} of "
            f"passage {doc.passage_id}, which has {len(doc.blocks)}"
        )
    return Citation(
        passage_id=doc.passage_id,
        block_start=raw.start_block_index,
        block_end=raw.end_block_index,
        cited_text=raw.cited_text,
    )


def _segments(result: claude.ClaudeResult, documents: Sequence[Document]) -> tuple[Segment, ...]:
    return tuple(
        Segment(text=raw.text, citations=tuple(_citation(c, documents) for c in raw.citations))
        for raw in result.segments
    )


def _finish(
    call: ClaudeCall,
    result: claude.ClaudeResult,
    *,
    mode: Mode,
    call_id: str,
    base: dict[str, Any],
    attempt: int,
    took_ms: int,
) -> Reply:
    """Price, log and check one finished call. Only a reply that ended normally comes back."""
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
        raise Refused(
            f"call {call_id}: the model declined to answer", call_id=call_id, cost_usd=usd
        )
    if status == "truncated":
        raise Truncated(
            f"call {call_id}: the reply was cut off ({result.stop_reason})",
            call_id=call_id,
            cost_usd=usd,
        )
    if status != "ok":
        raise GatewayError(f"call {call_id}: unexpected stop reason {result.stop_reason!r}")
    return Reply(
        call_id=call_id,
        role=call.role.name,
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
        segments=_segments(result, call.documents),
    )


async def _complete(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    schema: type[BaseModel] | None,
    documents: Sequence[Document],
    timeout_s: float,
    retry_of: str | None = None,
) -> Reply:
    call = claude_call(role, prompt, user, schema, documents)
    mode = recording.current_mode()
    if recording.replays(mode, call.key):
        mode = "replay"  # recorded already: answered from the recording, nothing paid
    call_id = _new_call_id()
    base = _claude_base(call, call_id, retry_of)

    guard: CapGuard | None = None
    again = False  # a no-thinking reply that thought out is asked once more (`_thought_out`)
    if mode == "replay":
        result = claude.ClaudeResult.model_validate(recording.load(call.key))
        attempt, took_ms = 1, 0
    else:
        wait_s = claude.timeout_for(call.request["max_tokens"], timeout_s)
        client = claude.make_client(get_settings(), wait_s)
        guard = CapGuard(base, _claude_worst(call, user))
        try:
            done = await with_retries(
                lambda: claude.send(client, call.request),
                classify=claude.classify,
                before_attempt=guard.before_attempt,
                log_failure=guard.log_failure,
            )
        finally:
            await client.close()
        result, attempt, took_ms = done.value, done.attempt, done.duration_ms
        again = retry_of is None and _thought_out(call, result)
        if mode == "record" and not again:  # a reply asked again is not kept to replay
            recording.save(call.key, result.model_dump())

    try:
        return _finish(
            call, result, mode=mode, call_id=call_id, base=base, attempt=attempt, took_ms=took_ms
        )
    except Truncated:
        if not again:
            raise
    finally:
        if guard is not None:  # the cost is logged, also for a refused or cut-off reply
            guard.settle(attempt)
    return await _complete(role, prompt, user, schema, documents, timeout_s, retry_of=call_id)


async def complete(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    *,
    documents: Sequence[Document] = (),
    timeout_s: float = CLAUDE_TIMEOUT_S,
) -> Reply:
    """Ask Claude for the role in config/models.yaml, with the prompt file as the fixed part
    and `user` as the changing part. With `documents`, each passage goes as a document with
    citations on, and `Reply.segments` carries the citations by passage ID. Raises Refused
    or Truncated instead of a partial reply."""
    return await _complete(role, prompt, user, None, documents, timeout_s)


async def stream(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    *,
    documents: Sequence[Document] = (),
    timeout_s: float = CLAUDE_TIMEOUT_S,
) -> AsyncIterator[StreamEvent]:
    """As `complete`, but the reply arrives as it is written: `text` and `citation` events
    in order, then one `done` event with the finished Reply.

    The request is retried only before the first event. If the reply turns out refused or
    cut off, the stream raises Refused or Truncated after the text it already gave. Text the
    caller has not shown yet must be thrown away. Text it already showed, such as checked
    sentences, is the caller's to handle: the page clears an answer that ends in an error.
    Replay mode gives the same events from a recording.

    A no-thinking reply that thought until its limit and gave no event is asked once more,
    as a new call that names the first (`_thought_out`). Nothing was shown, so the caller sees
    only the second reply.
    """
    # aclosing: a caller that stops reading closes the inner stream at once, so its cost is
    # logged and its hold given back then, not when the generator is collected.
    async with aclosing(
        _stream(role, prompt, user, documents=documents, timeout_s=timeout_s)
    ) as events:
        async for event in events:
            yield event


async def _stream(
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    *,
    documents: Sequence[Document],
    timeout_s: float,
    retry_of: str | None = None,
) -> AsyncGenerator[StreamEvent]:
    call = claude_call(role, prompt, user, None, documents)
    mode = recording.current_mode()
    if recording.replays(mode, call.key):
        mode = "replay"  # recorded already: answered from the recording, nothing paid
    call_id = _new_call_id()
    base = _claude_base(call, call_id, retry_of)

    if mode == "replay":
        result = claude.ClaudeResult.model_validate(recording.load(call.key))
        for number, segment in enumerate(_segments(result, call.documents)):
            if segment.text:
                yield StreamEvent(kind="text", segment=number, text=segment.text)
            for citation in segment.citations:
                yield StreamEvent(kind="citation", segment=number, citation=citation)
        replayed = _finish(
            call, result, mode=mode, call_id=call_id, base=base, attempt=1, took_ms=0
        )
        yield StreamEvent(kind="done", reply=replayed)
        return

    client = claude.make_client(get_settings(), timeout_s)
    guard = CapGuard(base, _claude_worst(call, user))
    opened_at: int | None = None  # the attempt that opened the stream
    finished = False
    written_chars = 0  # the text streamed so far: the bound of a stream that does not finish
    given = False  # an event reached the caller: the reply is never asked again after that
    try:
        opened = await with_retries(
            lambda: claude.open_stream(client, call.request),
            classify=claude.classify,
            before_attempt=guard.before_attempt,
            log_failure=guard.log_failure,
        )
        opened_at = opened.attempt
        live = opened.value
        started = time.perf_counter()
        try:
            async for number, piece in claude.stream_pieces(live):
                given = True
                if isinstance(piece, str):
                    written_chars += len(piece)
                    yield StreamEvent(kind="text", segment=number, text=piece)
                else:
                    cited = _citation(piece, call.documents)
                    yield StreamEvent(kind="citation", segment=number, citation=cited)
            message = await live.get_final_message()
        except Exception as error:  # a failure after the first event is logged, never retried
            failure = claude.classify(error) or Failure("error", type(error).__name__)
            took = opened.duration_ms + elapsed_ms(started)
            # A stream that broke after it opened was billed for its prompt and for what it
            # had written. That is counted as its cost, as an upper bound and marked so, and
            # the hold is given back: the full worst case would overstate it (session D's read
            # of bbfb050: abandoned answers would have filled the cap).
            _write(
                base,
                opened.attempt,
                failure.status,
                duration_ms=took,
                error=failure.detail,
                cost_usd=_claude_bound(call, user, written_chars),
                cost_complete=False,
            )
            finished = True
            guard.settle(opened.attempt)
            if claude.classify(error) is None:
                raise
            raise ProviderError(failure.status, failure.detail) from error
        finally:
            await live.close()
        finished = True
    finally:
        if opened_at is not None and not finished:  # the caller stopped reading
            # A visitor who leaves mid-answer: the prompt and what was written so far were
            # billed. The same bound as above is its cost, and the hold is given back.
            _write(
                base,
                opened_at,
                "error",
                error="StreamClosedEarly",
                cost_usd=_claude_bound(call, user, written_chars),
                cost_complete=False,
            )
            guard.settle(opened_at)
        await client.close()

    result = claude.result_from_message(message)
    again = retry_of is None and not given and _thought_out(call, result)
    if mode == "record" and not again:  # a reply asked again is not kept to replay
        recording.save(call.key, result.model_dump())
    took_ms = opened.duration_ms + elapsed_ms(started)
    reply: Reply | None = None
    try:
        reply = _finish(
            call,
            result,
            mode=mode,
            call_id=call_id,
            base=base,
            attempt=opened.attempt,
            took_ms=took_ms,
        )
    except Truncated:
        if not again:
            raise
    finally:
        guard.settle(opened.attempt)  # the cost is logged, also for a refused or cut-off reply
    if reply is None:  # thought out with nothing shown: asked once more, as a new call
        async with aclosing(
            _stream(role, prompt, user, documents=documents, timeout_s=timeout_s, retry_of=call_id)
        ) as again_events:
            async for event in again_events:
                yield event
        return
    yield StreamEvent(kind="done", reply=reply)


async def complete_structured[M: BaseModel](
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    schema: type[M],
    *,
    timeout_s: float = CLAUDE_TIMEOUT_S,
) -> Structured[M]:
    """As complete, with the reply held to the JSON schema of `schema` and parsed into it."""
    reply = await _complete(role, prompt, user, schema, (), timeout_s)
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
    if recording.replays(mode, key):
        mode = "replay"  # recorded already: answered from the recording, nothing paid
    call_id = _new_call_id()
    base: dict[str, Any] = {
        "call_id": call_id,
        "provider": "google",
        "model": model.id,
        "items": len(items),
    }
    chars = sum(len(text) for text in items)

    guard: CapGuard | None = None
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
        guard = CapGuard(base, worst)
        try:
            done = await with_retries(
                lambda: gemini.send(client, model.id, items, dim),
                classify=gemini.classify,
                before_attempt=guard.before_attempt,
                log_failure=guard.log_failure,
                # Many texts in one call is a bulk job, which waits out a per-minute quota. A
                # visitor's question (one to three forms) keeps the short tries.
                patience=BULK if len(items) > BULK_TEXTS else None,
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
    if guard is not None:
        guard.settle(attempt)  # the cost is logged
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
