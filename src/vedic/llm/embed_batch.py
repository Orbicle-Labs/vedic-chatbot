"""Gemini embeddings through the Batch API, at the batch price.

    job = await submit_embed_batch([EmbedItem(key=h, text=t), ...], dim=1536)
    job = await poll_embed_batch(job.job_id)        # until job.status == "ended"
    results = await fetch_embed_batch(job.job_id)   # one EmbedBatchResult per key, in order

The requests go inline, each text as its own Content, so each gets its own vector. Google
returns the results in the order sent, so the job file keeps the keys in that order. Each
text passes the same checks as `embed`, and uses the same recording as a one-text `embed`
call, so `vedic.llm.testing.register_vectors` serves replay mode.

A live call waits for `providers.gemini_paid_tier` in config/app.yaml, as `embed` does. The
cap is checked at the batch price before submitting, and the cost is logged once, at the
first fetch, from the per-text token counts Google returns.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from google.genai import types as genai_types
from pydantic import BaseModel, ConfigDict, field_validator

from vedic.core.config import get_settings
from vedic.core.ids import content_hash
from vedic.llm import cost, gateway, gemini, ledger, recording
from vedic.llm.batch import _KEY, jobs_dir
from vedic.llm.config import model_book
from vedic.llm.errors import GatewayError
from vedic.llm.recording import Mode
from vedic.llm.retry import no_resend, with_retries

INLINE_LIMIT_BYTES = 18_000_000  # Google takes inline batches under 20 MB
ENDED = {"SUCCEEDED", "FAILED", "CANCELLED", "EXPIRED", "PARTIALLY_SUCCEEDED"}


class EmbedItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    text: str

    @field_validator("key")
    @classmethod
    def _key_fits(cls, value: str) -> str:
        if not _KEY.match(value):
            raise ValueError("a batch key is 1 to 64 letters, digits, - or _")
        return value


class EmbedJob(BaseModel):
    """The job file. It holds IDs, counts and money, never text."""

    job_id: str
    mode: Mode
    model: str
    dim: int
    created: str
    status: Literal["submitted", "ended", "fetched"]
    state: str = ""
    keys: list[str]
    request_keys: dict[str, str]
    chars: int
    worst_usd: float
    cost_usd: float = 0.0
    cost_complete: bool = True
    counts: dict[str, int] = {}


class EmbedBatchResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    status: Literal["succeeded", "errored", "missing"]
    vector: list[float] = []
    tokens: int | None = None
    error: str | None = None


def _job_path_for(job_id: str) -> Any:
    safe = job_id.replace("/", "_")
    if not _KEY.match(safe.replace(".", "_")):
        raise GatewayError(f"not a job ID: {job_id!r}")
    return jobs_dir() / f"{safe}.json"


def _save(job: EmbedJob) -> None:
    path = _job_path_for(job.job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(job.model_dump_json(indent=2) + "\n", encoding="utf-8")


def load_embed_job(job_id: str) -> EmbedJob:
    path = _job_path_for(job_id)
    if not path.is_file():
        raise GatewayError(f"no job file for {job_id}")
    return EmbedJob.model_validate_json(path.read_text(encoding="utf-8"))


def _base(job_id: str, items: int) -> dict[str, Any]:
    return {
        "call_id": job_id.replace("/", "_")[:64],
        "provider": "google",
        "model": model_book().embedding.id,
        "items": items,
    }


async def submit_embed_batch(
    items: Sequence[EmbedItem], *, dim: int, timeout_s: float = gateway.EMBED_TIMEOUT_S
) -> EmbedJob:
    if not items:
        raise GatewayError("an embedding batch needs at least one item")
    keys = [item.key for item in items]
    if len(set(keys)) != len(keys):
        raise GatewayError("batch keys repeat")
    request_keys = {
        item.key: recording.request_key(gateway.embedding_request([item.text], dim))
        for item in items
    }  # also checks each text's length and the size
    texts = [item.text for item in items]
    if sum(len(text.encode("utf-8")) for text in texts) > INLINE_LIMIT_BYTES:
        raise GatewayError("the texts pass the inline batch limit: split the batch")
    model = model_book().embedding
    chars = sum(len(text) for text in texts)
    worst = chars * (model.usd_in_batch or model.usd_in) / cost.PER_MILLION
    mode = recording.current_mode()
    job = EmbedJob(
        job_id=f"embed-{content_hash(*keys, str(dim), length=16)}",
        mode=mode,
        model=model.id,
        dim=dim,
        created=ledger.now_utc().isoformat(timespec="seconds"),
        status="ended" if mode == "replay" else "submitted",
        keys=keys,
        request_keys=request_keys,
        chars=chars,
        worst_usd=worst,
    )
    if mode == "replay":
        _save(job)
        return job

    if not model_book().gemini_paid_tier:
        raise GatewayError(
            "live Gemini calls are off until the lead confirms a paid tier: "
            "providers.gemini_paid_tier in config/app.yaml (issue #12)"
        )
    base = _base(job.job_id, len(items))
    source = genai_types.EmbeddingsBatchJobSource(
        inlined_requests=genai_types.EmbedContentBatch(
            contents=gemini.build_contents(texts),
            config=genai_types.EmbedContentConfig(output_dimensionality=dim),
        )
    )
    client = gemini.make_client(get_settings(), timeout_s)
    # Held from before it is sent, in one step with the cap check (`vedic.llm.holds`).
    guard = gateway.CapGuard(base, worst)
    try:
        done = await with_retries(
            lambda: client.aio.batches.create_embeddings(model=model.id, src=source),
            classify=no_resend(gemini.classify),  # a second batch would be paid unseen
            before_attempt=guard.before_attempt,
            log_failure=guard.log_failure,
        )
    finally:
        await gemini.close(client)
    name = done.value.name or ""
    if not name:
        # The batch may exist and cannot be fetched without its name: the hold stays.
        guard.settle(done.attempt, unknown="NoJobName")
        raise GatewayError("Google returned a batch job without a name")
    gateway._write(
        base, done.attempt, "ok", stop_reason="batch_submitted", duration_ms=done.duration_ms
    )
    job = job.model_copy(update={"job_id": name})
    _save(job)
    guard.settle(done.attempt)  # the job file holds the worst case from here to the fetch
    return job


async def poll_embed_batch(job_id: str, *, timeout_s: float = gateway.EMBED_TIMEOUT_S) -> EmbedJob:
    job = load_embed_job(job_id)
    if job.mode == "replay" or job.status != "submitted":
        return job
    client = gemini.make_client(get_settings(), timeout_s)
    try:
        remote = await client.aio.batches.get(name=job_id)
    finally:
        await gemini.close(client)
    state = str(getattr(remote.state, "value", remote.state) or "").removeprefix("JOB_STATE_")
    status: Literal["submitted", "ended"] = "ended" if state in ENDED else "submitted"
    job = job.model_copy(update={"status": status, "state": state})
    _save(job)
    return job


def _results_path(job_id: str) -> Any:
    return _job_path_for(job_id).with_suffix(".results.jsonl")


async def fetch_embed_batch(
    job_id: str, *, timeout_s: float = gateway.EMBED_TIMEOUT_S
) -> list[EmbedBatchResult]:
    """One result per key, in the order submitted. Logs the cost once."""
    job = load_embed_job(job_id)
    if job.status == "fetched":
        with _results_path(job_id).open(encoding="utf-8") as handle:
            return [EmbedBatchResult.model_validate_json(line) for line in handle if line.strip()]
    if job.status != "ended":
        raise GatewayError(f"job {job_id} has not ended yet: poll it first")

    results: list[EmbedBatchResult] = []
    if job.mode == "replay":
        for key in job.keys:
            replayed = gemini.EmbedResult.model_validate(recording.load(job.request_keys[key]))
            results.append(
                EmbedBatchResult(
                    key=key,
                    status="succeeded",
                    vector=replayed.vectors[0],
                    tokens=replayed.input_tokens,
                )
            )
    else:
        client = gemini.make_client(get_settings(), timeout_s)
        try:
            remote = await client.aio.batches.get(name=job_id)
        finally:
            await gemini.close(client)
        answers = list(getattr(remote.dest, "inlined_embed_content_responses", None) or [])
        for position, key in enumerate(job.keys):
            if position >= len(answers):
                results.append(EmbedBatchResult(key=key, status="missing", error="missing"))
                continue
            answer = answers[position]
            embedding = getattr(answer.response, "embedding", None)
            if answer.error is not None or embedding is None or not embedding.values:
                code = getattr(answer.error, "code", None)
                results.append(EmbedBatchResult(key=key, status="errored", error=f"code {code}"))
                continue
            token_count = getattr(answer.response, "token_count", None)
            results.append(
                EmbedBatchResult(
                    key=key,
                    status="succeeded",
                    vector=list(embedding.values),
                    tokens=round(token_count) if token_count is not None else None,
                )
            )
        if job.mode == "record":
            for result in results:
                if result.status == "succeeded":
                    replay = gemini.EmbedResult(vectors=[result.vector], input_tokens=result.tokens)
                    recording.save(job.request_keys[result.key], replay.model_dump())

    wrong = [r.key for r in results if r.status == "succeeded" and len(r.vector) != job.dim]
    if wrong:
        raise GatewayError(f"job {job_id}: {len(wrong)} vectors are not of size {job.dim}")
    model = model_book().embedding
    price = model.usd_in_batch or model.usd_in
    known = [r.tokens for r in results if r.status == "succeeded" and r.tokens is not None]
    complete = len(known) == sum(r.status == "succeeded" for r in results)
    tokens = sum(known) if complete else job.chars  # characters as an upper bound
    usd = tokens * price / cost.PER_MILLION
    if job.mode != "replay":
        gateway._write(
            _base(job_id, len(job.keys)),
            1,
            "ok",
            stop_reason="batch_fetched",
            input_tokens=tokens,
            cost_usd=usd,
            cost_complete=complete,
        )
    _results_path(job_id).write_text(
        "".join(r.model_dump_json() + "\n" for r in results), encoding="utf-8"
    )
    counts = {s: sum(r.status == s for r in results) for s in {r.status for r in results}}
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
