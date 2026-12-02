"""The operating modes (ARCHITECTURE 11 and 13, task C3.13): only `normal` makes a Claude call.
Fakes and invented text only; the gateway has nothing recorded, so any model call would fail."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from vedic.answer.approved import ApprovedAnswer, exact_key
from vedic.answer.lists import Listing, ListRow
from vedic.answer.pipeline import PASSAGES_SHOWN, Event, Mode, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.replies import fixed_reply
from vedic.answer.understand import Turn
from vedic.contracts.models import (
    Candidate,
    Decision,
    Passage,
    Selection,
    Sentence,
    Understanding,
)
from vedic.llm.testing import temp_gateway

QUESTION = "Why is the invented lamp kept burning?"
POOL = [
    Passage(
        passage_id=f"p{n}",
        record_id=f"r{n}",
        mantra_id=f"rig/1/1/{n}",
        work_id="wa",
        lang="en",
        text=f"Invented passage {n}.",
    )
    for n in range(1, 11)
]


class Retriever:
    def __init__(self) -> None:
        self.calls = 0

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.calls += 1
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class NoSelect:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        raise AssertionError("no selector call outside normal mode")


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}


def services(retriever: Retriever | None = None) -> Services:
    def lists(question: str) -> Listing | None:
        if "Testadeva" not in question:
            return None
        return Listing(kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=("rig/1/1/1",)),))

    return Services(
        retriever=retriever or Retriever(), selector=NoSelect(), works=works, find_list=lists
    )


async def run(question: str, svc: Services, mode: Mode) -> list[Event]:
    return [e async for e in answer_question(question, request_id="m", services=svc, mode=mode)]


@pytest.fixture(autouse=True)
def no_recordings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)


async def test_off_answers_busy_with_no_call_of_any_kind() -> None:
    retriever = Retriever()
    events = await run(QUESTION, services(retriever), "off")
    assert [e.kind for e in events] == ["done"]
    assert events[-1].fixed_text == fixed_reply("busy", "en", "Latn")
    assert retriever.calls == 0
    assert events[-1].record is not None and events[-1].record.mode == "off"


async def test_approved_only_without_an_approved_answer_says_so_and_calls_no_model() -> None:
    retriever = Retriever()
    events = await run("Kya yeh deepak hai?", services(retriever), "approved_only")
    done = events[-1]
    assert done.decision is Decision.DECLINED
    assert done.fixed_text == fixed_reply("limited", "hi", "Latn")
    assert retriever.calls == 0
    assert done.record is not None and done.record.call_ids == ()


async def test_a_list_by_code_is_not_given_in_approved_only() -> None:
    # Audit 2.2: approved_only gives only the committee's answers (RUNBOOK 3); a list by code
    # once went out before the mode was read. The whole table is in test_mode_table.py.
    events = await run("Which mantras have the deity Testadeva?", services(), "approved_only")
    assert [e.kind for e in events if e.kind != "stage"] == ["done"]
    assert events[-1].fixed_text == fixed_reply("limited", "en", "Latn")


async def test_a_list_by_code_is_still_given_in_passages_only() -> None:
    events = await run("Which mantras have the deity Testadeva?", services(), "passages_only")
    assert [e.kind for e in events if e.kind != "stage"] == ["list", "done"]
    assert events[-1].decision is Decision.ANSWERED


async def test_passages_only_shows_the_top_passages_as_stored_with_their_references() -> None:
    events = await run(QUESTION, services(), "passages_only")
    assert [e.kind for e in events if e.kind != "stage"] == ["passages", "done"]
    shown = events[-2].passages
    assert len(shown) == PASSAGES_SHOWN
    assert [s.passage_id for s in shown] == [f"p{n}" for n in range(1, PASSAGES_SHOWN + 1)]
    assert shown[0].text == "Invented passage 1."
    assert shown[0].reference.display == "Rigveda 1.1.1 · An Invented Commentary"
    done = events[-1]
    assert done.fixed_text == fixed_reply("passages_only", "en", "Latn")
    assert done.answer is not None and len(done.answer.references) == PASSAGES_SHOWN
    assert done.record is not None
    assert done.record.mode == "passages_only" and done.record.call_ids == ()


async def test_passages_only_with_nothing_found_is_not_found() -> None:
    class Empty(Retriever):
        async def retrieve(self, understanding: Understanding) -> list[Candidate]:
            return []

    events = await run(QUESTION, services(Empty()), "passages_only")
    assert events[-1].fixed_text == fixed_reply("not_found", "en", "Latn")


# D-62: past the daily cap (may_pay False), the exact question is still served, at no cost.

STORED = ApprovedAnswer(
    approved_answer_id="aa-invented",
    question=QUESTION,
    language="en",
    sentences=(Sentence(text="An invented approved sentence."),),
)


class ExactStore:
    def __init__(self) -> None:
        self.nearest_calls = 0

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        self.nearest_calls += 1
        return [(STORED, 0.99)]

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        return STORED if key == exact_key(STORED.question) and language == "en" else None


async def capped(question: str, store: ExactStore) -> list[Event]:
    svc = dataclasses.replace(services(), approved=store)
    return [
        e
        async for e in answer_question(
            question, request_id="m", services=svc, mode="approved_only", may_pay=False
        )
    ]


async def test_past_the_cap_the_exact_question_is_served_with_no_call() -> None:
    store = ExactStore()
    events = await capped("why is the invented lamp kept   burning?", store)
    done = events[-1]
    assert done.decision is Decision.APPROVED
    assert store.nearest_calls == 0
    assert done.record is not None
    assert done.record.approved_by == "exact" and done.record.may_pay is False
    assert done.record.call_ids == ()


async def test_past_the_cap_a_similar_question_gets_the_limited_reply() -> None:
    store = ExactStore()
    events = await capped("Why is the invented lamp always burning?", store)
    assert events[-1].fixed_text == fixed_reply("limited", "en", "Latn")
    assert store.nearest_calls == 0  # no embedding past the cap


async def test_a_follow_up_never_takes_the_exact_match_past_the_cap() -> None:
    # Its words lean on the earlier turns, so the same words could be another question.
    store = ExactStore()
    svc = dataclasses.replace(services(), approved=store)
    earlier = (Turn(question="An earlier invented question?", answer="An earlier answer."),)
    events = [
        e
        async for e in answer_question(
            STORED.question,
            request_id="m",
            services=svc,
            earlier=earlier,
            mode="approved_only",
            may_pay=False,
        )
    ]
    assert events[-1].fixed_text == fixed_reply("limited", "en", "Latn")
    assert events[-1].record is not None and events[-1].record.approved_by is None
