"""The retriever: arms in parallel, fusion at mantra level, and the pool. Invented passages."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

import pytest

from vedic.contracts.models import Hit, Passage, QuestionForms, Route, Understanding
from vedic.search.retriever import PipelineRetriever, RetrieverSettings


def passage(pid: str, mantra: str, lang: str, work: str = "WorkA") -> Passage:
    return Passage(
        passage_id=pid,
        record_id=f"{work}|{mantra}|1",
        mantra_id=mantra,
        work_id=work,
        lang=lang,
        text=f"invented text {pid}",
    )


PASSAGES = [
    passage("m1-hi-1", "rig/1/1/1", "hi"),
    passage("m1-en-1", "rig/1/1/1", "en", "WorkB"),
    passage("m1-sa-1", "rig/1/1/1", "sa", "WorkC"),
    passage("m1-hi-2", "rig/1/1/1", "hi", "WorkD"),
    passage("m2-en-1", "rig/1/1/2", "en"),
    passage("m2-hi-1", "rig/1/1/2", "hi", "WorkB"),
    passage("m3-hi-1", "rig/1/1/3", "hi"),
]


class MemoryStore:
    def __init__(self, passages: Sequence[Passage]) -> None:
        self.by_id = {p.passage_id: p for p in passages}

    async def passages(self, passage_ids: Sequence[str]) -> dict[str, Passage]:
        return {pid: self.by_id[pid] for pid in passage_ids if pid in self.by_id}

    async def passages_of_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[Passage]]:
        return {m: [p for p in self.by_id.values() if p.mantra_id == m] for m in mantra_ids}


class FakeArm:
    def __init__(self, name: str, hits: Sequence[tuple[str, str | None, int]]) -> None:
        self.name = name
        self._hits = hits
        self.asked: list[int] = []

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        self.asked.append(k)
        return [
            Hit(
                arm=self.name,
                unit="passage" if pid else "mantra",
                unit_id=pid or mantra,
                mantra_id=mantra,
                passage_id=pid,
                rank=rank,
                score=1.0,
            )
            for mantra, pid, rank in self._hits
        ]


class FailingArm:
    name = "dense_passage"

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        raise RuntimeError("invented failure")


SETTINGS = RetrieverSettings(
    weights={"exact_mantra": 2.0, "kw_passage": 1.0, "dense_passage": 1.0},
    k={"exact_mantra": 10, "kw_passage": 50, "dense_passage": 50},
)
QUESTION = Understanding(
    route=Route.SPECIFIC,
    user_language="hi",
    user_script="Deva",
    standalone_question="an invented question",
    forms=QuestionForms(original="an invented question"),
)


def retrieve(arms: Sequence[object], settings: RetrieverSettings = SETTINGS) -> list:  # type: ignore[type-arg]
    retriever = PipelineRetriever(arms, MemoryStore(PASSAGES), settings)  # type: ignore[arg-type]
    return asyncio.run(retriever.retrieve(QUESTION))


def test_the_settings_come_from_the_enabled_arms_of_the_pipeline() -> None:
    settings = RetrieverSettings.from_pipeline()
    assert settings.weights == {
        "exact_mantra": 2.0,
        "kw_passage": 1.0,
        "dense_passage": 1.0,
        "kw_roman": 1.0,  # kept by experiment E5
    }
    assert settings.k == {"exact_mantra": 10, "kw_passage": 50, "dense_passage": 50, "kw_roman": 30}
    assert (settings.rrf_k, settings.top_mantras, settings.max_passages) == (60, 12, 80)


def test_the_arms_run_at_the_same_time() -> None:
    started = asyncio.Event()

    class Waiting(FakeArm):
        async def search(self, understanding: Understanding, k: int) -> list[Hit]:
            await asyncio.wait_for(started.wait(), timeout=1)
            return await super().search(understanding, k)

    class Starting(FakeArm):
        async def search(self, understanding: Understanding, k: int) -> list[Hit]:
            started.set()
            return await super().search(understanding, k)

    pool = retrieve(
        [
            Waiting("kw_passage", [("rig/1/1/1", "m1-hi-1", 1)]),
            Starting("dense_passage", [("rig/1/1/2", "m2-en-1", 1)]),
        ]
    )
    assert {c.passage.passage_id for c in pool} >= {"m1-hi-1", "m2-en-1"}


def test_each_arm_gets_its_own_k_and_disabled_arms_are_not_asked() -> None:
    kw, card = FakeArm("kw_passage", []), FakeArm("kw_card", [])
    retrieve([kw, card])
    assert kw.asked == [50] and card.asked == []


def test_a_failing_arm_is_left_out_and_the_others_still_count() -> None:
    pool = retrieve([FailingArm(), FakeArm("kw_passage", [("rig/1/1/3", "m3-hi-1", 1)])])
    assert pool[0].passage.passage_id == "m3-hi-1"


def test_direct_hits_come_first_in_mantra_order_then_other_commentaries_in_turn() -> None:
    exact = FakeArm("exact_mantra", [("rig/1/1/1", None, 1)])
    kw = FakeArm("kw_passage", [("rig/1/1/2", "m2-en-1", 1), ("rig/1/1/1", "m1-en-1", 2)])
    pool = retrieve([exact, kw])
    order = [(c.passage.passage_id, c.reason) for c in pool]
    assert order == [
        ("m1-en-1", "hit"),  # rig/1/1/1 is first after fusion: exact (weight 2) and kw agree
        ("m2-en-1", "hit"),
        ("m1-hi-1", "same_mantra"),  # then one passage per mantra in turn, Hindi first
        ("m2-hi-1", "same_mantra"),
        ("m1-hi-2", "same_mantra"),
        ("m1-sa-1", "same_mantra"),
    ]


def test_a_candidate_carries_its_mantra_score_and_the_arms_that_found_it() -> None:
    exact = FakeArm("exact_mantra", [("rig/1/1/1", None, 1)])
    kw = FakeArm("kw_passage", [("rig/1/1/1", "m1-en-1", 1)])
    pool = retrieve([exact, kw])
    first, later = pool[0], pool[1]
    assert first.arms == ["kw_passage"] and later.arms == ["exact_mantra", "kw_passage"]
    assert first.fused_score == pytest.approx(2.0 / 61 + 1 / 61)


def test_the_pool_stops_at_its_limit() -> None:
    small = RetrieverSettings(weights=SETTINGS.weights, k=SETTINGS.k, max_passages=3)
    pool = retrieve(
        [FakeArm("exact_mantra", [("rig/1/1/1", None, 1), ("rig/1/1/2", None, 2)])], small
    )
    assert len(pool) == 3


def test_a_hit_on_a_mantra_outside_the_top_does_not_enter_the_pool() -> None:
    narrow = RetrieverSettings(weights=SETTINGS.weights, k=SETTINGS.k, top_mantras=1)
    kw = FakeArm("kw_passage", [("rig/1/1/1", "m1-hi-1", 1), ("rig/1/1/3", "m3-hi-1", 2)])
    pool = retrieve([kw], narrow)
    assert all(c.passage.mantra_id == "rig/1/1/1" for c in pool)


def test_no_hits_give_an_empty_pool() -> None:
    assert retrieve([FakeArm("kw_passage", [])]) == []
