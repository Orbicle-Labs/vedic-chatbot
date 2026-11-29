"""The embedder, in replay mode or with a fake gateway call. Invented text only."""

from __future__ import annotations

import asyncio
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import vedic.search.embed as embed_module
from vedic.llm.config import model_book
from vedic.llm.testing import register_vectors, temp_gateway
from vedic.search.embed import (
    EmbedItem,
    GeminiEmbedder,
    archive_key,
    document_item,
    embed_into_archive,
    estimate,
    format_text,
    passage_title,
    shorten,
)
from vedic.search.vectors import FULL_DIM, VectorArchive

MODEL = model_book().embedding


def full_vector(seed: int) -> list[float]:
    return [float((seed * 7 + index) % 11 + 1) for index in range(FULL_DIM)]


def new_archive(tmp_path: Path) -> VectorArchive:
    return VectorArchive(tmp_path / "vectors", model_id=MODEL.id)


ITEMS = [
    document_item(f"invented passage number {n}", f"Rigveda 1.1.{n}, WorkA") for n in (1, 2, 3)
]


# ---------------------------------------------------------------- texts and keys


def test_a_document_is_sent_with_its_title() -> None:
    assert format_text("doc-v1", "some text", "Rigveda 1.1.1, WorkA") == (
        "title: Rigveda 1.1.1, WorkA | text: some text"
    )


def test_a_document_without_a_title_says_none() -> None:
    assert format_text("doc-v1", "some text") == "title: none | text: some text"


def test_queries_and_similar_texts_carry_their_task() -> None:
    assert (
        format_text("query-v1", "who is the guest?")
        == "task: search result | query: who is the guest?"
    )
    assert format_text("sym-v1", "who is the guest?") == (
        "task: sentence similarity | query: who is the guest?"
    )


def test_an_unknown_format_is_an_error() -> None:
    with pytest.raises(KeyError):
        format_text("doc-v9", "text")


def test_a_passage_title_names_the_veda_the_reference_and_the_work() -> None:
    assert passage_title("rig/1/1/1", "WorkA") == "Rigveda 1.1.1, WorkA"
    assert passage_title("sama/1245", "WorkB") == "Samaveda 1245, WorkB"
    assert passage_title("atharva/1/16/0/3", "WorkC") == "Atharvaveda 1.16.0.3, WorkC"


def test_the_archive_key_changes_with_the_text_the_format_and_the_model() -> None:
    key = archive_key("model-a", "doc-v1", "text")
    assert len(key) == 32 and key == archive_key("model-a", "doc-v1", "text")
    assert key != archive_key("model-b", "doc-v1", "text")
    assert key != archive_key("model-a", "query-v1", "text")
    assert key != archive_key("model-a", "doc-v1", "text ")


def test_a_shortened_vector_is_the_prefix_at_unit_length() -> None:
    assert shorten([3.0, 4.0, 12.0], 2) == [0.6, 0.8]
    short = shorten(full_vector(1), 1536)
    assert len(short) == 1536
    assert math.isclose(math.sqrt(sum(v * v for v in short)), 1.0)


def test_a_vector_cannot_be_shortened_past_its_size_or_from_zero() -> None:
    with pytest.raises(ValueError, match="size 2"):
        shorten([1.0, 0.0], 3)
    with pytest.raises(ValueError, match="zero"):
        shorten([0.0, 0.0], 1)


# ---------------------------------------------------------------- the archive run, replayed


def test_embedding_the_same_items_twice_pays_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    monkeypatch.setattr(embed_module, "TEXTS_PER_CALL", 2)
    register_vectors(
        env.recordings,
        texts=[i.sent for i in ITEMS[:2]],
        dim=FULL_DIM,
        vectors=[full_vector(1), full_vector(2)],
        input_tokens=20,
    )
    register_vectors(
        env.recordings,
        texts=[ITEMS[2].sent],
        dim=FULL_DIM,
        vectors=[full_vector(3)],
        input_tokens=10,
    )
    store = new_archive(tmp_path)
    first = asyncio.run(embed_into_archive(ITEMS, store, model_id=MODEL.id))
    assert (first.embedded, first.calls, first.input_tokens) == (3, 2, 30)
    assert store.get([ITEMS[2].key(MODEL.id)])[0].tolist() == full_vector(3)

    # A second run, with no recordings at all: any call would fail in replay mode.
    temp_gateway(tmp_path / "second", monkeypatch.setenv)
    second = asyncio.run(embed_into_archive(ITEMS, new_archive(tmp_path), model_id=MODEL.id))
    assert (second.embedded, second.already_archived, second.calls, second.cost_usd) == (0, 3, 0, 0)


def test_the_estimate_counts_only_what_is_not_archived(tmp_path: Path) -> None:
    store = new_archive(tmp_path)
    store.add([ITEMS[0].key(MODEL.id)], ["doc-v1"], [full_vector(1)])
    found = estimate([*ITEMS, ITEMS[1]], store, MODEL)
    chars = len(ITEMS[1].sent) + len(ITEMS[2].sent)
    assert (found.items, found.already_archived, found.chars) == (2, 1, chars)
    assert math.isclose(found.usd_upper, chars * MODEL.usd_in / 1_000_000)


# ---------------------------------------------------------------- the archive run, faked


class FakeGateway:
    """Stands in for vedic.llm.embed and counts the calls in flight."""

    def __init__(self, fail_on_call: int | None = None) -> None:
        self.in_flight = 0
        self.most_in_flight = 0
        self.calls = 0
        self.fail_on_call = fail_on_call

    async def __call__(self, texts: list[str], *, dim: int) -> Any:
        self.calls += 1
        if self.calls == self.fail_on_call:
            raise RuntimeError("invented failure")
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        await asyncio.sleep(0.01)
        self.in_flight -= 1
        vectors = [full_vector(len(text))[:dim] for text in texts]
        return SimpleNamespace(
            call_id=f"c{self.calls}", vectors=vectors, input_tokens=None, cost_usd=0.001
        )


def many_items(count: int) -> list[EmbedItem]:
    return [document_item(f"invented text {n}", None) for n in range(count)]


def test_at_most_four_calls_run_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeGateway()
    monkeypatch.setattr(embed_module, "embed", fake)
    monkeypatch.setattr(embed_module, "TEXTS_PER_CALL", 1)
    result = asyncio.run(
        embed_into_archive(many_items(12), new_archive(tmp_path), model_id=MODEL.id)
    )
    assert result.calls == 12 and fake.most_in_flight == 4
    assert result.input_tokens is None  # a call that reports no tokens makes the total unknown


def test_a_failed_call_keeps_every_call_that_came_back_even_in_its_own_wave(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D's run on #97: a call failed for good, and its wave's paid vectors were thrown away.
    monkeypatch.setattr(embed_module, "TEXTS_PER_CALL", 1)
    monkeypatch.setattr(embed_module, "VECTORS_PER_SHARD", 2)
    monkeypatch.setattr(embed_module, "embed", FakeGateway(fail_on_call=3))
    items = many_items(4)
    with pytest.raises(RuntimeError, match="invented failure"):
        asyncio.run(embed_into_archive(items, new_archive(tmp_path), model_id=MODEL.id))
    assert len(new_archive(tmp_path)) == 3  # wave 1 whole, and call 4 of the failing wave

    fake = FakeGateway()
    monkeypatch.setattr(embed_module, "embed", fake)
    rerun = asyncio.run(embed_into_archive(items, new_archive(tmp_path), model_id=MODEL.id))
    assert (rerun.embedded, rerun.already_archived, fake.calls) == (1, 3, 1)


def test_queries_are_sent_in_the_query_format_at_the_size_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[list[str], int]] = []

    async def fake(texts: list[str], *, dim: int) -> Any:
        sent.append((texts, dim))
        return SimpleNamespace(vectors=[[1.0] * dim for _ in texts])

    monkeypatch.setattr(embed_module, "embed", fake)
    vectors = asyncio.run(GeminiEmbedder(dim=1536).embed_queries(["who is the guest?"]))
    assert sent == [(["task: search result | query: who is the guest?"], 1536)]
    assert len(vectors) == 1 and len(vectors[0]) == 1536
