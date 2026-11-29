"""Gemini embeddings through the Batch API. Replay mode and a fake API. Invented text only."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vedic.llm import embed_batch as module
from vedic.llm import gemini as gemini_module
from vedic.llm import ledger
from vedic.llm.config import model_book
from vedic.llm.embed_batch import (
    EmbedItem,
    fetch_embed_batch,
    load_embed_job,
    poll_embed_batch,
    submit_embed_batch,
)
from vedic.llm.errors import GatewayError
from vedic.llm.testing import GatewayEnv, register_vectors

DIM = 128
ITEMS = [
    EmbedItem(key="e1", text="An invented line about a lamp."),
    EmbedItem(key="e2", text="An invented line about stones."),
]


@pytest.fixture
def jobs(gateway_env: GatewayEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "jobs"
    monkeypatch.setenv("VEDIC_LLM_JOBS", str(folder))
    return folder


async def test_a_replayed_embedding_batch_gives_one_vector_per_key(
    jobs: Path, gateway_env: GatewayEnv
) -> None:
    for number, item in enumerate(ITEMS, start=1):
        register_vectors(
            gateway_env.recordings, texts=[item.text], dim=DIM, vectors=[[number / 10] * DIM]
        )
    job = await submit_embed_batch(ITEMS, dim=DIM)
    results = await fetch_embed_batch(job.job_id)
    assert [(r.key, r.status, r.vector[0]) for r in results] == [
        ("e1", "succeeded", 0.1),
        ("e2", "succeeded", 0.2),
    ]
    assert load_embed_job(job.job_id).status == "fetched"
    assert not gateway_env.ledger.exists()


async def test_a_live_embedding_batch_waits_for_the_paid_tier(
    jobs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    off = model_book().model_copy(update={"gemini_paid_tier": False})  # the switch off
    monkeypatch.setattr(module, "model_book", lambda: off)
    with pytest.raises(GatewayError, match="paid tier"):
        await submit_embed_batch(ITEMS, dim=DIM)
    assert ledger.reserved_usd(jobs) == 0


# ---------------------------------------------------------------- a fake API


class _Batches:
    def __init__(self, answers: list[Any]) -> None:
        self.answers = answers
        self.state = "JOB_STATE_RUNNING"
        self.created: list[Any] = []

    async def create_embeddings(self, *, model: str, src: Any) -> Any:
        self.created.append(src)
        return SimpleNamespace(name="batches/invented123")

    async def get(self, *, name: str) -> Any:
        dest = SimpleNamespace(inlined_embed_content_responses=self.answers)
        return SimpleNamespace(state=SimpleNamespace(value=self.state), dest=dest)


def _answer(value: float | None, tokens: float = 7.0) -> Any:
    if value is None:
        return SimpleNamespace(response=None, error=SimpleNamespace(code=400))
    embedding = SimpleNamespace(values=[value] * DIM)
    return SimpleNamespace(
        response=SimpleNamespace(embedding=embedding, token_count=tokens), error=None
    )


def _go_live(monkeypatch: pytest.MonkeyPatch, answers: list[Any]) -> _Batches:
    batches = _Batches(answers)
    client = SimpleNamespace(aio=SimpleNamespace(batches=batches))

    async def no_close(client: Any) -> None:
        return None

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    book = model_book().model_copy(update={"gemini_paid_tier": True})
    monkeypatch.setattr(module, "model_book", lambda: book)
    monkeypatch.setattr(gemini_module, "make_client", lambda settings, timeout_s: client)
    monkeypatch.setattr(gemini_module, "close", no_close)
    return batches


async def test_a_live_embedding_batch_maps_results_by_position_and_holds_its_cost(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    batches = _go_live(monkeypatch, [_answer(0.5), _answer(None)])
    job = await submit_embed_batch(ITEMS, dim=DIM)
    assert job.job_id == "batches/invented123"
    [source] = batches.created
    assert len(source.inlined_requests.contents) == 2  # each text its own Content
    assert ledger.reserved_usd(jobs) == pytest.approx(job.worst_usd)

    assert (await poll_embed_batch(job.job_id)).status == "submitted"
    batches.state = "JOB_STATE_SUCCEEDED"
    assert (await poll_embed_batch(job.job_id)).state == "SUCCEEDED"

    results = await fetch_embed_batch(job.job_id)
    assert [(r.key, r.status) for r in results] == [("e1", "succeeded"), ("e2", "errored")]
    assert results[0].tokens == 7
    price = model_book().embedding.usd_in_batch
    assert price is not None
    lines = ledger.read(gateway_env.ledger)[0]
    assert [line.stop_reason for line in lines] == ["batch_submitted", "batch_fetched"]
    assert lines[-1].cost_usd == pytest.approx(7 * price / 1_000_000)
    assert ledger.reserved_usd(jobs) == 0  # the hold is released at fetch
    assert await fetch_embed_batch(job.job_id) == results  # from the saved file


async def test_a_vector_of_the_wrong_size_is_an_error(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrong = SimpleNamespace(
        response=SimpleNamespace(embedding=SimpleNamespace(values=[0.1] * 3), token_count=2),
        error=None,
    )
    batches = _go_live(monkeypatch, [wrong, _answer(0.5)])
    job = await submit_embed_batch(ITEMS, dim=DIM)
    batches.state = "JOB_STATE_SUCCEEDED"
    await poll_embed_batch(job.job_id)
    with pytest.raises(GatewayError, match="not of size"):
        await fetch_embed_batch(job.job_id)
