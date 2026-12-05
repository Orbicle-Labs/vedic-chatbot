"""Claude through the Message Batches API: submit, poll and fetch, at the batch discount.

    job = await submit_batch("sets", ("sets", 1), [BatchItem(key=h, user=text), ...])
    job = await poll_batch(job.job_id)              # until job.status == "ended"
    results = await fetch_batch(job.job_id)         # one BatchResult per key

Every item carries the caller's own key (rule 10: a hash of its input, prompt version and
model) as the batch's custom_id, and its result comes back under that key. Each item's request
is exactly what `complete` would send, so replay and record mode use the same recordings.

The job is kept in a file under ../vedic-local/work/ops/jobs, so a job can be polled and
fetched after a crash. It stands in for the table ops.jobs until task D1.3. Before submitting,
the daily cap is checked against the highest cost the batch can have, with no discount
(rule 4). From then until the first fetch, that worst case is held: every later cap check
counts it as spent (`ledger.reserved_usd`). The fetch logs the real cost and releases the
hold, also when the batch failed, was cancelled or expired. Fetching again reads the saved
results and costs nothing.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

from vedic.core.config import get_settings
from vedic.core.ids import content_hash
from vedic.llm import claude, cost, gateway, ledger, recording
from vedic.llm.config import model_book
from vedic.llm.errors import GatewayError
from vedic.llm.ledger import JOBS_ENV, jobs_dir
from vedic.llm.prompts import PromptRef
from vedic.llm.recording import Mode
from vedic.llm.retry import no_resend, with_retries

__all__ = [
    "JOBS_ENV",
    "BatchItem",
    "BatchJob",
    "BatchResult",
    "fetch_batch",
    "jobs_dir",
    "load_job",
    "parse_results",
    "poll_batch",
    "submit_batch",
]

_KEY = re.compile(r"^[A-Za-z0-9_-]{1,64}$")  # what the API accepts as a custom_id
MAX_ITEMS = 100_000  # the API's limit per batch

ItemStatus = Literal["succeeded", "refused", "truncated", "errored", "canceled", "expired"]


class BatchItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    user: str

    @field_validator("key")
    @classmethod
    def _key_fits(cls, value: str) -> str:
        if not _KEY.match(value):
            raise ValueError("a batch key is 1 to 64 letters, digits, - or _")
        return value


class BatchJob(BaseModel):
    """The job file. It holds IDs, counts and money, never text."""

    job_id: str
    mode: Mode
    role: str
    model: str
    prompt: str
    prompt_sha: str
    shared_sha: str = ""  # the hash of the text shared by every item, such as a topic list
    created: str
    status: Literal["submitted", "ended", "fetched"]
    keys: list[str]
    request_keys: dict[str, str]  # item key -> recording key
    worst_usd: float
    counts: dict[str, int] = {}
    cost_usd: float = 0.0
    cost_complete: bool = True


class BatchResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    status: ItemStatus
    text: str = ""
    stop_reason: str | None = None
    error: str | None = None  # an error type, never text


def _job_path(job_id: str) -> Path:
    if not _KEY.match(job_id.replace(".", "_")):
        raise GatewayError(f"not a job ID: {job_id!r}")
    return jobs_dir() / f"{job_id}.json"


def _save(job: BatchJob) -> None:
    path = _job_path(job.job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(job.model_dump_json(indent=2) + "\n", encoding="utf-8")


def load_job(job_id: str) -> BatchJob:
    path = _job_path(job_id)
    if not path.is_file():
        raise GatewayError(f"no job file for {job_id}")
    return BatchJob.model_validate_json(path.read_text(encoding="utf-8"))


def _results_path(job_id: str) -> Path:
    return _job_path(job_id).with_suffix(".results.jsonl")


def _status_of(result: claude.ClaudeResult) -> ItemStatus:
    status = gateway._STOP_STATUS.get(result.stop_reason, "error")
    if status == "ok":
        return "succeeded"
    if status in ("refused", "truncated"):
        return status
    return "errored"


def batch_hold_usd(
    role: str,
    prompt: PromptRef | tuple[str, int],
    users: Sequence[str],
    *,
    schema: type[BaseModel] | None = None,
    shared: str = "",
) -> float:
    """What the gateway holds against the daily cap for a batch of these user turns until it
    is fetched: the worst case `submit_batch` takes, one token a character and every reply at
    its role's max_tokens, at the undiscounted price. A command prints it beside its own
    estimate, so the cap's room is planned on the figure that is held. No call is made."""
    if not users:
        return 0.0
    call = gateway.claude_call(role, prompt, users[0], schema, for_batch=True, shared=shared)
    return sum(gateway._claude_worst(call, user) for user in users)


async def submit_batch(
    role: str,
    prompt: PromptRef | tuple[str, int],
    items: Sequence[BatchItem],
    *,
    schema: type[BaseModel] | None = None,
    timeout_s: float = gateway.CLAUDE_TIMEOUT_S,
    shared: str = "",
) -> BatchJob:
    """`shared` is text the same in every item, such as a topic list. It goes first in each
    user turn and is cached with the prompt file, so it is paid in full only on a cache write."""
    if not 1 <= len(items) <= MAX_ITEMS:
        raise GatewayError(f"a batch holds 1 to {MAX_ITEMS} items, got {len(items)}")
    keys = [item.key for item in items]
    if len(set(keys)) != len(keys):
        raise GatewayError("batch keys repeat")
    calls = {
        item.key: gateway.claude_call(
            role, prompt, item.user, schema, for_batch=True, shared=shared
        )
        for item in items
    }
    first = calls[keys[0]]
    worst = sum(gateway._claude_worst(calls[i.key], i.user) for i in items)
    mode = recording.current_mode()
    base = gateway._claude_base(first, call_id=f"batch-{content_hash(*keys, length=12)}")
    base["items"] = len(items)
    job = BatchJob(
        job_id="",
        mode=mode,
        role=role,
        model=first.model.id,
        prompt=first.prompt.ref.label,
        prompt_sha=first.prompt.sha,
        shared_sha=content_hash(shared, length=12) if shared else "",
        created=ledger.now_utc().isoformat(timespec="seconds"),
        status="submitted",
        keys=keys,
        request_keys={key: call.key for key, call in calls.items()},
        worst_usd=worst,
    )

    if mode == "replay":
        job = job.model_copy(update={"job_id": base["call_id"], "status": "ended"})
        _save(job)
        return job

    # The whole batch's worst case is held from before it is sent, in one step with the cap
    # check, so no call and no other batch can take the same room meanwhile (`vedic.llm.holds`).
    guard = gateway.CapGuard(base, worst)
    requests = [{"custom_id": key, "params": call.request} for key, call in calls.items()]
    client = claude.make_client(get_settings(), timeout_s)
    try:
        done = await with_retries(
            lambda: client.messages.batches.create(requests=requests),  # type: ignore[arg-type]
            classify=no_resend(claude.classify),  # a second batch would be paid unseen
            before_attempt=guard.before_attempt,
            log_failure=guard.log_failure,
        )
    finally:
        await client.close()
    submitted = {**base, "call_id": done.value.id[:64]}  # the same ID as the fetch line
    gateway._write(
        submitted, done.attempt, "ok", stop_reason="batch_submitted", duration_ms=done.duration_ms
    )
    job = job.model_copy(update={"job_id": done.value.id})
    _save(job)
    # From here the job file holds the worst case, until the first fetch. Released only now:
    # for a moment both count, which is the safe side.
    guard.settle(done.attempt)
    return job


async def poll_batch(job_id: str, *, timeout_s: float = gateway.CLAUDE_TIMEOUT_S) -> BatchJob:
    job = load_job(job_id)
    if job.mode == "replay" or job.status != "submitted":
        return job
    client = claude.make_client(get_settings(), timeout_s)
    try:
        batch = await client.messages.batches.retrieve(job_id)
    finally:
        await client.close()
    counts = batch.request_counts.model_dump()
    status: Literal["submitted", "ended"] = (
        "ended" if batch.processing_status == "ended" else "submitted"
    )
    job = job.model_copy(update={"status": status, "counts": counts})
    _save(job)
    return job


class ItemUsage(BaseModel):
    """One reply's tokens, as the provider reports them. Numbers only."""

    model_config = ConfigDict(frozen=True)

    key: str
    status: str
    input_tokens: int = 0
    output_tokens: int = 0  # thinking included: max_tokens counts both
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    stop_reason: str | None = None


async def batch_usage(
    batch_id: str, *, timeout_s: float = gateway.CLAUDE_TIMEOUT_S
) -> list[ItemUsage]:
    """Each reply's token usage of a batch that has ended, read again from the provider.

    Reading a batch's results again is free, for as long as the provider keeps them, so this
    writes nothing to the call log: the batch's cost was logged once, where it was fetched.
    It needs no job file, so it also reads a batch sent from the other laptop with the same
    organisation's key."""
    if not _KEY.match(batch_id.replace(".", "_")):
        raise GatewayError(f"not a batch ID: {batch_id!r}")
    client = claude.make_client(get_settings(), timeout_s)
    usage: list[ItemUsage] = []
    try:
        decoder = await client.messages.batches.results(batch_id)
        async for entry in decoder:
            outcome: Any = entry.result
            if outcome.type == "succeeded":
                result = claude.result_from_message(outcome.message)
                usage.append(
                    ItemUsage(
                        key=entry.custom_id,
                        status="succeeded",
                        input_tokens=result.input_tokens,
                        output_tokens=result.output_tokens,
                        cache_read_tokens=result.cache_read_tokens,
                        cache_write_tokens=result.cache_write_tokens,
                        stop_reason=result.stop_reason,
                    )
                )
            else:
                usage.append(ItemUsage(key=entry.custom_id, status=outcome.type))
    finally:
        await client.close()
    return usage


def _read_results(job_id: str) -> list[BatchResult]:
    with _results_path(job_id).open(encoding="utf-8") as handle:
        return [BatchResult.model_validate_json(line) for line in handle if line.strip()]


async def fetch_batch(
    job_id: str, *, timeout_s: float = gateway.CLAUDE_TIMEOUT_S
) -> list[BatchResult]:
    """One result per key, in the order the keys were submitted. Logs the cost once."""
    job = load_job(job_id)
    if job.status == "fetched":
        return _read_results(job_id)
    if job.status != "ended":
        raise GatewayError(f"job {job_id} has not ended yet: poll it first")

    found: dict[str, claude.ClaudeResult] = {}
    failed: dict[str, BatchResult] = {}
    if job.mode == "replay":
        for key in job.keys:
            found[key] = claude.ClaudeResult.model_validate(recording.load(job.request_keys[key]))
    else:
        client = claude.make_client(get_settings(), timeout_s)
        try:
            decoder = await client.messages.batches.results(job_id)
            async for entry in decoder:
                outcome: Any = entry.result
                if outcome.type == "succeeded":
                    found[entry.custom_id] = claude.result_from_message(outcome.message)
                else:
                    error = getattr(getattr(outcome, "error", None), "error", None)
                    failed[entry.custom_id] = BatchResult(
                        key=entry.custom_id,
                        status=outcome.type,
                        error=getattr(error, "type", None) or outcome.type,
                    )
        finally:
            await client.close()
        if job.mode == "record":
            for key, result in found.items():
                recording.save(job.request_keys[key], result.model_dump())

    results = [
        BatchResult(
            key=key,
            status=_status_of(found[key]),
            text=found[key].text,
            stop_reason=found[key].stop_reason,
        )
        if key in found
        else failed.get(key, BatchResult(key=key, status="expired", error="missing"))
        for key in job.keys
    ]
    model = model_book().claude_model(model_book().role(job.role))
    usd, complete = 0.0, True
    for result in found.values():
        item_usd, item_complete = cost.claude_cost(
            model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_read_tokens=result.cache_read_tokens,
            cache_write_tokens=result.cache_write_tokens,
            discount=model_book().batch_discount,
        )
        usd += item_usd
        complete = complete and item_complete
    if job.mode != "replay":
        base = {
            "call_id": job_id[:64],
            "provider": "anthropic",
            "model": job.model,
            "role": job.role,
            "prompt": job.prompt,
            "prompt_sha": job.prompt_sha,
            "items": len(job.keys),
        }
        gateway._write(
            base,
            1,
            "ok",
            stop_reason="batch_fetched",
            input_tokens=sum(r.input_tokens for r in found.values()),
            output_tokens=sum(r.output_tokens for r in found.values()),
            cache_read_tokens=sum(r.cache_read_tokens for r in found.values()),
            cache_write_tokens=sum(r.cache_write_tokens for r in found.values()),
            cost_usd=usd,
            cost_complete=complete,
        )
    path = _results_path(job_id)
    path.write_text("".join(r.model_dump_json() + "\n" for r in results), encoding="utf-8")
    counts = {
        status: sum(r.status == status for r in results) for status in {r.status for r in results}
    }
    _save(
        job.model_copy(
            update={
                "status": "fetched",
                "cost_usd": usd,
                "cost_complete": complete,
                "counts": counts,
            }
        )
    )
    return results


def parse_results[M: BaseModel](results: Sequence[BatchResult], schema: type[M]) -> dict[str, M]:
    """The succeeded results parsed into `schema`, by key. A result that does not fit is left
    out; compare the count with the number of keys."""
    parsed: dict[str, M] = {}
    for result in results:
        if result.status != "succeeded":
            continue
        try:
            parsed[result.key] = schema.model_validate(json.loads(result.text))
        except (ValueError, TypeError):
            continue
    return parsed
