"""Live calls through the gateway. Paid: never runs in CI or in a plain pytest run.

    uv run pytest -m paid tests/integration/llm -s

One Haiku call (about $0.0001) and one embedding call of two short texts (well under $0.0001).
Both are logged to the real call log, ../vedic-local/work/ops/llm_calls.jsonl. Invented text only.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from vedic.llm import Document, complete, embed, ledger, stream
from vedic.llm.config import model_book

pytestmark = pytest.mark.paid

FIXTURE_PROMPTS = Path(__file__).resolve().parents[2] / "fixtures" / "prompts"


def _logged(call_id: str) -> list[ledger.CallRecord]:
    return [record for record in ledger.read()[0] if record.call_id == call_id]


async def test_one_haiku_call_runs_and_its_cost_is_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VEDIC_PROMPTS_DIR", str(FIXTURE_PROMPTS))
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")

    reply = await complete("understand", ("ping", 1), "Is the line open?")

    assert reply.model == model_book().claude["haiku"].id
    assert reply.stop_reason == "end_turn"
    assert reply.text.strip()
    assert reply.cost_usd > 0
    [line] = [record for record in _logged(reply.call_id) if record.status == "ok"]
    assert line.cost_usd == reply.cost_usd
    print(
        f"\nHAIKU call={reply.call_id} attempts={reply.attempts} stop={reply.stop_reason} "
        f"in={reply.usage.input_tokens} out={reply.usage.output_tokens} "
        f"thinking={reply.usage.thinking_tokens} cost=${reply.cost_usd:.6f} "
        f"complete={reply.cost_complete} ms={reply.duration_ms}"
    )


async def test_two_texts_in_one_embed_call_give_two_different_vectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not model_book().gemini_paid_tier:
        pytest.skip("live Gemini calls wait for providers.gemini_paid_tier (issue #12)")
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    texts = [
        "An invented sentence about a lamp left burning by a river at dawn.",
        "A second invented line, about counting smooth stones in a dry field.",
    ]

    result = await embed(texts, dim=768)

    assert len(result.vectors) == 2
    assert all(len(vector) == 768 for vector in result.vectors)
    assert result.vectors[0] != result.vectors[1]
    norms = [math.sqrt(sum(x * x for x in vector)) for vector in result.vectors]
    [line] = [record for record in _logged(result.call_id) if record.status == "ok"]
    assert line.items == 2
    print(
        f"\nEMBED call={result.call_id} attempts={result.attempts} dim={result.dim} "
        f"tokens={result.input_tokens} cost=${result.cost_usd:.8f} complete={result.cost_complete} "
        f"ms={result.duration_ms} norms={[round(n, 4) for n in norms]}"
    )


async def test_a_streamed_reply_cites_passages_by_id_and_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One Sonnet call through the role write_normal, about a cent. Invented passages."""
    monkeypatch.setenv("VEDIC_PROMPTS_DIR", str(FIXTURE_PROMPTS))
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    documents = [
        Document(
            passage_id="p-lamp",
            title="An invented work",
            blocks=("The lamp is lit at dawn. ", "It burns until the river wakes."),
        ),
        Document(passage_id="p-stone", blocks=("Stones are counted in the dry field.",)),
    ]
    kinds: list[str] = []
    reply = None
    async for event in stream(
        "write_normal", ("cite", 1), "When is the lamp lit?", documents=documents
    ):
        kinds.append(event.kind)
        reply = event.reply or reply

    assert reply is not None and reply.stop_reason == "end_turn"
    assert kinds[-1] == "done" and "text" in kinds
    citations = [c for segment in reply.segments for c in segment.citations]
    assert citations, "the reply cites nothing"
    by_id = {doc.passage_id: doc for doc in documents}
    for citation in citations:
        blocks = by_id[citation.passage_id].blocks
        assert citation.cited_text == "".join(blocks[citation.block_start : citation.block_end])
    print(
        f"\nCITED call={reply.call_id} model={reply.model} events={len(kinds)} "
        f"citations={[(c.passage_id, c.block_start, c.block_end) for c in citations]} "
        f"in={reply.usage.input_tokens} out={reply.usage.output_tokens} "
        f"thinking={reply.usage.thinking_tokens} cost=${reply.cost_usd:.5f} ms={reply.duration_ms}"
    )


async def test_a_small_batch_is_submitted_polled_and_fetched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Two Haiku items through the batch API, at half price: a fraction of a cent."""
    import asyncio

    from vedic.llm.batch import BatchItem, fetch_batch, poll_batch, submit_batch

    monkeypatch.setenv("VEDIC_PROMPTS_DIR", str(FIXTURE_PROMPTS))
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setenv("VEDIC_LLM_JOBS", str(tmp_path / "jobs"))
    items = [BatchItem(key="live-1", user="First check."), BatchItem(key="live-2", user="Second.")]
    job = await submit_batch("sets", ("ping", 1), items)
    for _ in range(36):  # up to 9 minutes
        job = await poll_batch(job.job_id)
        if job.status == "ended":
            break
        await asyncio.sleep(15)
    assert job.status == "ended", "the batch did not end within 9 minutes"
    results = await fetch_batch(job.job_id)
    assert [r.key for r in results] == ["live-1", "live-2"]
    assert all(r.status == "succeeded" and r.text.strip() for r in results)
    fetched = [r for r in ledger.read()[0] if r.call_id == job.job_id[:64]]
    assert fetched and fetched[-1].cost_usd > 0
    print(f"\nBATCH job={job.job_id} cost=${fetched[-1].cost_usd:.6f} counts={job.counts}")
