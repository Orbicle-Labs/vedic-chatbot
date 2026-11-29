"""The deep path's collect, choose and read steps (C3.2). Fakes only, invented text."""

from __future__ import annotations

import pytest

from vedic.answer.collect import (
    DOCUMENT_OVERHEAD_TOKENS,
    Collected,
    DeepSettings,
    choose_mantras,
    collect,
    estimate_tokens,
    read_whole,
)
from vedic.contracts.models import Candidate, Passage, QuestionForms, Route, Understanding


def passage(mantra: str, record: str, n: int, text: str = "An invented piece.") -> Passage:
    return Passage(
        passage_id=f"{mantra}|{record}#{n}",
        record_id=f"{record}|{mantra}",
        mantra_id=mantra,
        work_id=record,
        lang="en",
        text=text,
    )


def sub(question: str) -> Understanding:
    return Understanding(
        route=Route.SPECIFIC,
        user_language="en",
        user_script="Latn",
        standalone_question=question,
        forms=QuestionForms(original=question),
    )


class Retriever:
    """Each sub-question finds the mantras its text names, as `rig/1/1/n` words."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.asked.append(understanding.standalone_question)
        found = []
        for word in understanding.standalone_question.split():
            mantra, _, work = word.partition("@")
            found.append(Candidate(passage=passage(mantra, work or "wa", 1), fused_score=1.0))
        return found


async def test_every_sub_question_is_searched_and_ranked_by_mantra() -> None:
    retriever = Retriever()
    got = await collect([sub("rig/1/1/1 rig/1/1/2"), sub("rig/1/1/2@wb")], [], retriever)
    assert retriever.asked == ["rig/1/1/1 rig/1/1/2", "rig/1/1/2@wb"]
    assert got.rankings == (("rig/1/1/1", "rig/1/1/2"), ("rig/1/1/2",))
    assert got.works["rig/1/1/2"] == frozenset({"wa", "wb"})
    assert got.tagged == ()


async def test_tagged_mantras_join_as_one_more_ranking() -> None:
    got = await collect(
        [sub("rig/1/1/1")], ["t.x"], Retriever(), topic_mantras=lambda ids: ["rig/2/1/1"]
    )
    assert got.tagged == ("rig/2/1/1",)
    assert choose_mantras(got, limit=5) == ["rig/1/1/1", "rig/2/1/1"]


def test_a_mantra_found_by_several_sub_questions_ranks_first() -> None:
    collected = Collected(
        rankings=(("a/1", "b/1"), ("c/1", "b/1"), ("d/1",)),
        works={},
    )
    assert choose_mantras(collected, limit=2) == ["b/1", "a/1"]


def test_a_tie_goes_to_the_mantra_more_works_agree_on() -> None:
    collected = Collected(
        rankings=(("a/1",), ("b/1",)),
        works={"a/1": frozenset({"w1"}), "b/1": frozenset({"w1", "w2"})},
    )
    assert choose_mantras(collected, limit=5) == ["b/1", "a/1"]


def test_whole_records_are_read_in_rank_order_until_the_limit_and_never_cut() -> None:
    ten = "x" * 27  # 27 Latin letters: 11 tokens by the estimate
    library = [
        passage("m/2", "w1", 1, ten),
        passage("m/2", "w1", 2, ten),  # record w1 of m/2: 22 tokens
        passage("m/1", "w1", 1, ten),  # record w1 of m/1: 11 tokens
        passage("m/1", "w2", 1, ten * 40),  # record w2 of m/1: 401 tokens, does not fit
        passage("m/1", "w3", 1, ten),  # record w3 of m/1: 11 tokens, still fits
    ]
    # Each passage also costs its document overhead: 161, 551, 161 and 322 for the records.
    budget = 44 + 4 * DOCUMENT_OVERHEAD_TOKENS + 10
    read = read_whole(library, ["m/1", "m/2"], max_tokens=budget)
    assert [p.passage_id for p in read] == ["m/1|w1#1", "m/1|w3#1", "m/2|w1#1", "m/2|w1#2"]


def test_devanagari_counts_about_twice_the_tokens_of_latin_letters() -> None:
    assert estimate_tokens("क" * 120) == 101
    assert estimate_tokens("a" * 270) == 101
    assert estimate_tokens("") == 1


def test_the_deep_settings_come_from_the_pipeline_file() -> None:
    DeepSettings.from_pipeline()  # session B's file as it is: loads, with values above 0
    given = {"deep": {"max_mantras": 7, "max_read_tokens": 900, "time_limit_s": 30}}
    assert DeepSettings.from_pipeline(given) == DeepSettings(
        max_mantras=7, max_read_tokens=900, time_limit_s=30
    )
    with pytest.raises(ValueError, match="above 0"):
        DeepSettings.from_pipeline(
            {"deep": {"max_mantras": 0, "max_read_tokens": 10, "time_limit_s": 1}}
        )
