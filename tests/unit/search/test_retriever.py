"""The retriever: arms in parallel, fusion at mantra level, and the pool. Invented passages."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from vedic.contracts.models import Hit, Passage, QuestionForms, Route, Understanding
from vedic.core.config import load_config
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


TWIN_WORKS = {"WorkC": "WorkD", "WorkD": "WorkC"}  # an author's Sanskrit and Hindi work
SAME_TEXT = {"rig/1/1/3": ["sama/7"], "sama/7": ["rig/1/1/3"]}
GROUP_PASSAGES = [passage("s7-en-1", "sama/7", "en"), passage("s7-hi-1", "sama/7", "hi", "WorkB")]


class MemoryStore:
    def __init__(self, passages: Sequence[Passage]) -> None:
        self.by_id = {p.passage_id: p for p in passages}
        self.asked: list[str] = []

    async def passages(self, passage_ids: Sequence[str]) -> dict[str, Passage]:
        return {pid: self.by_id[pid] for pid in passage_ids if pid in self.by_id}

    async def passages_of_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[Passage]]:
        return {m: [p for p in self.by_id.values() if p.mantra_id == m] for m in mantra_ids}

    async def twins(self, passage_ids: Sequence[str]) -> dict[str, list[Passage]]:
        self.asked.append("twins")
        found: dict[str, list[Passage]] = {}
        for pid in passage_ids:
            asked = self.by_id[pid]
            twin = TWIN_WORKS.get(asked.work_id)
            found[pid] = [
                p
                for p in self.by_id.values()
                if p.work_id == twin and p.mantra_id == asked.mantra_id
            ]
        return found

    async def same_text_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[str]]:
        self.asked.append("same_text")
        return {m: SAME_TEXT.get(m, []) for m in mantra_ids}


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
        "kw_passage": 0.25,  # E8 interim (#133)
        "dense_passage": 2.0,  # E8 interim (#133)
        "kw_roman": 1.0,  # kept by experiment E5
        "dense_question": 2.0,  # kept by E2 (#284), on in pipeline version 1 (B2.8)
    }
    assert settings.k == {
        "exact_mantra": 10,
        "kw_passage": 50,
        "dense_passage": 50,
        "kw_roman": 30,
        "dense_question": 50,
    }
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


# ---------------------------------------------------------------- a copy with other settings (#102)


def test_a_copy_with_a_smaller_pool_leaves_the_first_retriever_as_it_was() -> None:
    arms = [FakeArm("exact_mantra", [("rig/1/1/1", None, 1), ("rig/1/1/2", None, 2)])]
    first = PipelineRetriever(arms, MemoryStore(PASSAGES), SETTINGS)  # type: ignore[arg-type]
    small = first.with_settings(replace(SETTINGS, max_passages=3))
    assert len(asyncio.run(small.retrieve(QUESTION))) == 3
    assert len(asyncio.run(first.retrieve(QUESTION))) == 6
    assert first.settings.max_passages == 80 and small.settings.max_passages == 3


def test_a_copy_can_enable_an_arm_that_was_off() -> None:
    card = FakeArm("kw_card", [("rig/1/1/3", "m3-hi-1", 1)])
    first = PipelineRetriever([card], MemoryStore(PASSAGES), SETTINGS)  # type: ignore[list-item]
    weights = {**SETTINGS.weights, "kw_card": 1.0}
    with_card = first.with_settings(
        replace(SETTINGS, weights=weights, k={**SETTINGS.k, "kw_card": 30})
    )
    pool = asyncio.run(with_card.retrieve(QUESTION))
    assert pool[0].passage.passage_id == "m3-hi-1"
    assert asyncio.run(first.retrieve(QUESTION)) == []


# ---------------------------------------------------------------- B2.3: twins and same-text mantras

TWINS_ON = RetrieverSettings(weights=SETTINGS.weights, k=SETTINGS.k, add_twins=True)
GROUPS_ON = RetrieverSettings(weights=SETTINGS.weights, k=SETTINGS.k, add_group_mantras=True)


def pool_with(arms: Sequence[object], settings: RetrieverSettings) -> tuple[list, MemoryStore]:  # type: ignore[type-arg]
    store = MemoryStore([*PASSAGES, *GROUP_PASSAGES])
    retriever = PipelineRetriever(arms, store, settings)  # type: ignore[arg-type]
    return asyncio.run(retriever.retrieve(QUESTION)), store


def test_the_switches_are_read_from_the_pipeline_twins_on_by_e4() -> None:
    settings = RetrieverSettings.from_pipeline()
    assert (settings.add_twins, settings.add_group_mantras) == (True, False)


def test_a_hit_passage_brings_its_twin_right_after_the_hits() -> None:
    kw = FakeArm("kw_passage", [("rig/1/1/1", "m1-hi-2", 1), ("rig/1/1/2", "m2-en-1", 2)])
    pool, _ = pool_with([kw], TWINS_ON)
    order = [(c.passage.passage_id, c.reason) for c in pool]
    assert order[:3] == [("m1-hi-2", "hit"), ("m2-en-1", "hit"), ("m1-sa-1", "twin")]
    twin = pool[2]
    assert twin.fused_score == pool[0].fused_score and twin.arms == ["kw_passage"]


def test_with_the_switches_off_the_store_is_not_asked_for_twins_or_groups() -> None:
    kw = FakeArm("kw_passage", [("rig/1/1/1", "m1-hi-2", 1), ("rig/1/1/3", "m3-hi-1", 2)])
    pool, store = pool_with([kw], SETTINGS)
    assert store.asked == []
    assert "sama/7" not in {c.passage.mantra_id for c in pool}


def test_a_same_text_mantra_in_another_veda_comes_last_with_its_mantras_score() -> None:
    kw = FakeArm("kw_passage", [("rig/1/1/3", "m3-hi-1", 1)])
    pool, _ = pool_with([kw], GROUPS_ON)
    order = [(c.passage.passage_id, c.reason) for c in pool]
    assert order == [
        ("m3-hi-1", "hit"),
        ("s7-hi-1", "same_mantra"),  # the same text in the Samaveda, Hindi first
        ("s7-en-1", "same_mantra"),
    ]
    assert pool[1].fused_score == pool[0].fused_score


def test_a_same_text_mantra_already_in_the_top_is_not_added_twice() -> None:
    kw = FakeArm("kw_passage", [("rig/1/1/3", "m3-hi-1", 1), ("sama/7", "s7-en-1", 2)])
    pool, _ = pool_with([kw], GROUPS_ON)
    ids = [c.passage.passage_id for c in pool]
    assert len(ids) == len(set(ids)) == 3


def test_twins_and_groups_stop_at_the_pool_limit() -> None:
    small = RetrieverSettings(
        weights=SETTINGS.weights, k=SETTINGS.k, max_passages=2, add_twins=True,
        add_group_mantras=True,
    )  # fmt: skip
    kw = FakeArm("kw_passage", [("rig/1/1/1", "m1-hi-2", 1), ("rig/1/1/3", "m3-hi-1", 2)])
    pool, _ = pool_with([kw], small)
    assert [c.reason for c in pool] == ["hit", "hit"]


# ---------------------------------------------------------------- caps on the twins (#129)

MORE_TWIN = passage("m1-sa-2", "rig/1/1/1", "sa", "WorkC")  # a second passage of the twin work


def pool_with_more(settings: RetrieverSettings) -> list:  # type: ignore[type-arg]
    store = MemoryStore([*PASSAGES, MORE_TWIN])
    kw = FakeArm("kw_passage", [("rig/1/1/1", "m1-hi-2", 1)])
    retriever = PipelineRetriever([kw], store, settings)  # type: ignore[list-item]
    return asyncio.run(retriever.retrieve(QUESTION))


def test_without_a_cap_every_twin_passage_of_a_hit_comes_in() -> None:
    reasons = [(c.passage.passage_id, c.reason) for c in pool_with_more(TWINS_ON)]
    assert reasons[1:3] == [("m1-sa-1", "twin"), ("m1-sa-2", "twin")]


def test_twins_per_hit_keeps_only_the_first_twin_passages_of_each_hit() -> None:
    pool = pool_with_more(replace(TWINS_ON, twins_per_hit=1))
    twins = [c.passage.passage_id for c in pool if c.reason == "twin"]
    assert twins == ["m1-sa-1"]
    assert "m1-sa-2" in {c.passage.passage_id for c in pool}  # it may still come as same_mantra


def test_max_twins_caps_the_twins_in_the_whole_pool() -> None:
    pool = pool_with_more(replace(TWINS_ON, max_twins=0))
    assert [c for c in pool if c.reason == "twin"] == []


def test_the_caps_are_read_from_the_pipeline_and_a_negative_one_is_refused() -> None:
    settings = RetrieverSettings.from_pipeline()
    assert (settings.twins_per_hit, settings.max_twins) == (1, None)  # E4 part 2
    config = load_config("pipeline")
    config["pool"]["max_twins"] = -1
    with pytest.raises(ValueError, match="cannot be negative"):
        RetrieverSettings.from_pipeline(config)


def test_a_yaml_boolean_is_not_taken_for_a_pool_limit() -> None:
    config = load_config("pipeline")
    config["pool"]["twins_per_hit"] = True  # a typo for 1 must not pass as 1 (A on #131)
    with pytest.raises(ValueError, match="whole number"):
        RetrieverSettings.from_pipeline(config)


# ------------------------------------------------------- weights without the dense arm (#144)

TUNED = RetrieverSettings(
    weights={"exact_mantra": 2.0, "kw_passage": 0.25, "kw_roman": 1.0, "dense_passage": 2.0},
    k={"exact_mantra": 10, "kw_passage": 50, "kw_roman": 30, "dense_passage": 50},
    without_dense={"exact_mantra": 2.0, "kw_passage": 1.0, "kw_roman": 1.0},
)


def first_mantra(arms: Sequence[object]) -> str:
    retriever = PipelineRetriever(arms, MemoryStore(PASSAGES), TUNED)  # type: ignore[arg-type]
    return asyncio.run(retriever.retrieve(QUESTION))[0].passage.mantra_id


def keyword_arms() -> list[FakeArm]:
    # The passage keyword hit is ranked 1, the Roman-term hit 2, on two different mantras.
    return [
        FakeArm("kw_passage", [("rig/1/1/1", "m1-hi-1", 1)]),
        FakeArm("kw_roman", [("rig/1/1/2", "m2-hi-1", 2)]),
    ]


def test_without_the_dense_arm_the_weights_measured_without_vectors_apply() -> None:
    # Tuned weights would put kw_roman (1.0 / 62) above kw_passage (0.25 / 61).
    assert first_mantra(keyword_arms()) == "rig/1/1/1"


def test_with_the_dense_arm_answering_the_tuned_weights_apply_even_with_no_hits() -> None:
    assert first_mantra([*keyword_arms(), FakeArm("dense_passage", [])]) == "rig/1/1/2"


def test_a_failing_dense_arm_counts_as_missing() -> None:
    class FailingDense:
        name = "dense_passage"

        async def search(self, understanding: Understanding, k: int) -> list[Hit]:
            raise RuntimeError("invented failure")

    assert first_mantra([*keyword_arms(), FailingDense()]) == "rig/1/1/1"


def test_the_fallback_weights_are_read_from_the_pipeline() -> None:
    settings = RetrieverSettings.from_pipeline()
    assert settings.without_dense == {"exact_mantra": 2.0, "kw_passage": 1.0, "kw_roman": 1.0}
    assert settings.weights_for({"exact_mantra", "kw_passage"})["kw_passage"] == 1.0
    assert settings.weights_for({"dense_passage"})["kw_passage"] == 0.25
