"""The dense arm on the typed question, and `prepare` (#156, #158). Invented questions; the
embedder and the Qdrant search are faked."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import pytest
import structlog.testing

import vedic.search.qdrant as qdrant
from vedic.contracts.models import QuestionForms, Route, Understanding
from vedic.core.config import load_config
from vedic.search.qdrant import DenseHit, DensePassageArm
from vedic.search.retriever import PipelineRetriever, RetrieverSettings

TYPED = "an invented question about rivers"


class CountingEmbedder:
    def __init__(self, fail_first: bool = False) -> None:
        self.calls: list[list[str]] = []
        self._fail_first = fail_first

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self._fail_first and len(self.calls) == 1:
            raise ConnectionError("invented failure")
        return [[float(len(text)), 1.0] for text in texts]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError


@pytest.fixture(autouse=True)
def fake_search(monkeypatch: pytest.MonkeyPatch) -> list[list[float]]:
    asked: list[list[float]] = []

    async def search(client: Any, alias: str, vector: Sequence[float], k: int) -> list[DenseHit]:
        asked.append(list(vector))
        return [DenseHit("p01", "rig/1/1/1", 0.9)]

    monkeypatch.setattr(qdrant, "search", search)
    return asked


def question(original: str = TYPED) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="en",
        user_script="Latn",
        standalone_question=original,
        forms=QuestionForms(original=original, devanagari="एक प्रश्न", english="a question"),
    )


def test_all_forms_embeds_every_form_and_prepare_does_nothing(fake_search: list[Any]) -> None:
    embedder = CountingEmbedder()
    arm = DensePassageArm(object(), embedder, "passages_mini", forms="all")  # type: ignore[arg-type]
    arm.prepare(TYPED)
    asyncio.run(arm.search(question(), k=5))
    assert embedder.calls == [[TYPED, "एक प्रश्न", "a question"]]
    assert len(fake_search) == 3


def test_typed_without_prepare_embeds_only_the_question_as_typed(fake_search: list[Any]) -> None:
    embedder = CountingEmbedder()
    arm = DensePassageArm(object(), embedder, "passages_mini", forms="typed")  # type: ignore[arg-type]
    asyncio.run(arm.search(question(), k=5))
    assert embedder.calls == [[TYPED]] and len(fake_search) == 1


def test_a_prepared_vector_is_used_and_nothing_is_embedded_at_search_time() -> None:
    embedder = CountingEmbedder()
    arm = DensePassageArm(object(), embedder, "passages_mini", forms="typed")  # type: ignore[arg-type]

    async def run() -> None:
        arm.prepare(f"  {TYPED} ")  # the same text, with spaces at its ends
        await asyncio.sleep(0)
        await arm.search(question(), k=5)

    asyncio.run(run())
    assert embedder.calls == [[f"  {TYPED} "]]  # one call, made by prepare


def test_a_prepared_call_that_failed_is_made_again_once() -> None:
    embedder = CountingEmbedder(fail_first=True)
    arm = DensePassageArm(object(), embedder, "passages_mini", forms="typed")  # type: ignore[arg-type]

    async def run() -> int:
        arm.prepare(TYPED)
        await asyncio.sleep(0)
        return len(await arm.search(question(), k=5))

    assert asyncio.run(run()) == 1
    assert len(embedder.calls) == 2


def test_the_retriever_prepares_every_arm_that_can() -> None:
    prepared: list[str] = []

    class Arm:
        name = "dense_passage"

        def prepare(self, text: str) -> None:
            prepared.append(text)

        async def search(self, understanding: Understanding, k: int) -> list[Any]:
            return []

    settings = RetrieverSettings(weights={"dense_passage": 2.0}, k={"dense_passage": 50})
    PipelineRetriever([Arm()], object(), settings).prepare(TYPED)  # type: ignore[list-item, arg-type]
    assert prepared == [TYPED]


def test_the_pipeline_runs_the_dense_arm_on_the_typed_question() -> None:
    assert load_config("pipeline")["embedding"]["query_forms"] == "typed"


def test_prepare_outside_a_running_loop_does_nothing_and_does_not_raise() -> None:
    embedder = CountingEmbedder()
    arm = DensePassageArm(object(), embedder, "passages_mini", forms="typed")  # type: ignore[arg-type]
    arm.prepare(TYPED)  # no event loop is running here
    asyncio.run(arm.search(question(), k=5))
    assert embedder.calls == [[TYPED]]  # embedded at search time instead


def test_a_search_without_a_prepared_vector_says_so_in_the_log() -> None:
    embedder = CountingEmbedder()
    arm = DensePassageArm(object(), embedder, "passages_mini", forms="typed")  # type: ignore[arg-type]

    async def run() -> None:
        arm.prepare("another invented text")  # prepared, but not for this question
        await asyncio.sleep(0)
        await arm.search(question(), k=5)

    with structlog.testing.capture_logs() as logs:
        asyncio.run(run())
    missed = [entry for entry in logs if entry["event"] == "dense_not_prepared"]
    assert missed == [{"event": "dense_not_prepared", "waiting": 1, "log_level": "info"}]
