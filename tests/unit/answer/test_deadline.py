"""Audit item 6.4: a deadline for the whole request, off by default.

`Services.deadline_s` (None: no deadline, today's behaviour) ends a request that runs past it.
What is still running is cancelled, and the last event is truthful: the checked sentences
already shown, as a partial answer with its notice and their references, or, with nothing
shown, the fixed busy reply. A sentence whose check the deadline cut is never shown. Slow
planning, slow writing and slow checking are tried apart, on fakes. Invented text only."""

from __future__ import annotations

import asyncio
import dataclasses
import time
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import deep_check, pipeline
from vedic.answer import understand as understand_step
from vedic.answer.collect import Collected, DeepSettings
from vedic.answer.deep import PartSentence, Written
from vedic.answer.deep_check import CheckOut, VerdictOut
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.planner import Plan, Planned
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.replies import fixed_reply
from vedic.answer.support import Supported
from vedic.answer.understand import UnderstandOut
from vedic.answer.writer import WriterEvent, documents_for
from vedic.contracts.models import (
    Candidate,
    Citation,
    Decision,
    Passage,
    QuestionForms,
    Selection,
    Sentence,
    SentenceChecks,
    Support,
    Understanding,
)
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

QUESTION = "Why is the invented lamp kept burning?"
DEADLINE = 0.3
SLOW = 5.0  # far past the deadline: a step that waits this long is cut
POOL = [
    Passage(
        passage_id=f"p{n}",
        record_id=f"r{n}",
        mantra_id=f"rig/1/1/{n}",
        work_id="wa",
        lang="en",
        text=f"The invented lamp {n} burns. It is never left out.",
    )
    for n in (1, 2)
]
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}
DOCS = {d.passage_id: d for d in documents_for(POOL, document_titles(POOL, WORKS))}
REPLY = Reply(
    call_id="c",
    role="invented",
    model="invented",
    prompt="invented",
    prompt_sha="0",
    text="",
    stop_reason="end_turn",
    usage=Usage(input_tokens=0, output_tokens=0),
    cost_usd=0.0,
    cost_complete=True,
    duration_ms=0,
    attempts=1,
    mode="replay",
)


def cited(text: str, passage_id: str) -> Sentence:
    block = DOCS[passage_id].blocks[0]
    return Sentence(
        text=text,
        citations=[Citation(passage_id=passage_id, cited_text=block, start_block=0, end_block=1)],
    )


FIRST = cited("One invented commentator says the lamp burns.", "p1")
SECOND = cited("Another invented commentator agrees.", "p2")


class Cancelled:
    """Notes that a slow step was cancelled, not left running."""

    def __init__(self) -> None:
        self.steps: list[str] = []

    async def wait(self, step: str) -> None:
        try:
            await asyncio.sleep(SLOW)
        except asyncio.CancelledError:
            self.steps.append(step)
            raise


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=["p1", "p2"], can_answer=True)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def model_routes(route: str, monkeypatch: pytest.MonkeyPatch) -> None:
    async def call(*args: Any, **kwargs: Any) -> Any:
        out = UnderstandOut(
            route=route,
            user_language="en",
            standalone_question=QUESTION,
            devanagari="",
            english="",
            sanskrit_terms=[],
            commentators=[],
            word_asked=None,
            clarify_question=None,
            clarify_options=[],
        )
        return Structured(value=out, reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", call)


async def ask(svc: Services) -> tuple[list[Event], float]:
    began = time.perf_counter()
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    return events, time.perf_counter() - began


def shown(events: Sequence[Event]) -> list[str]:
    return [e.sentence.text for e in events if e.sentence is not None]


# The normal path: sentences are shown as their checks finish.


def normal(
    monkeypatch: pytest.MonkeyPatch, cut: Cancelled, *, slow_write: bool, slow_check: bool
) -> Services:
    model_routes("specific", monkeypatch)

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[WriterEvent]:
        # A streaming writer takes a moment for each sentence; a checked sentence is shown
        # when the writer next speaks, as today.
        yield WriterEvent(kind="sentence", sentence=FIRST)
        await asyncio.sleep(0.02)
        yield WriterEvent(kind="sentence", sentence=SECOND)
        await asyncio.sleep(0.02)
        if slow_write:
            await cut.wait("write")
        yield WriterEvent(kind="done", reply=REPLY)

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        if slow_check and sentence.text == SECOND.text:
            await cut.wait("check")
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}), reply=REPLY)

    monkeypatch.setattr(pipeline, "write", write)
    monkeypatch.setattr(pipeline, "check_support", check)
    return Services(retriever=Retriever(), selector=Selector(), works=works, deadline_s=DEADLINE)


@pytest.mark.parametrize("slow", ["write", "check"])
async def test_on_the_normal_path_the_deadline_keeps_the_checked_sentences_as_partial(
    slow: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    cut = Cancelled()
    svc = normal(monkeypatch, cut, slow_write=slow == "write", slow_check=slow == "check")
    events, took = await ask(svc)
    assert took < SLOW / 2
    assert cut.steps == [slow]  # the slow step was cancelled, not left running
    done = events[-1]
    assert done.kind == "done" and done.decision is Decision.PARTIAL
    assert done.fixed_text == fixed_reply("partial", "en", "Latn")
    assert shown(events) == [FIRST.text]  # the second was never shown, checked or not
    references = [e for e in events if e.kind == "references"]
    assert [r.display for r in references[-1].references] == [
        "Rigveda 1.1.1 · An Invented Commentary"
    ]
    assert references[-1].reference_numbers == {"p1": 1}
    assert done.record is not None and done.record.deadline_stage == "write"


async def test_a_fast_answer_inside_the_deadline_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    svc = normal(monkeypatch, Cancelled(), slow_write=False, slow_check=False)
    events, _ = await ask(svc)
    assert events[-1].decision is Decision.ANSWERED
    assert shown(events) == [FIRST.text, SECOND.text]
    assert events[-1].record is not None and events[-1].record.deadline_stage is None


# The deep path: nothing is shown before its check is done.


def deep(monkeypatch: pytest.MonkeyPatch, cut: Cancelled, slow: str | None) -> Services:
    model_routes("theme", monkeypatch)

    async def plan(u: Understanding, **_: Any) -> Planned:
        if slow == "plan":
            await cut.wait("plan")
        subs = tuple(
            u.model_copy(update={"standalone_question": q, "forms": QuestionForms(original=q)})
            for q in ("Why does the invented lamp burn?", "Who keeps the invented lamp?")
        )
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    async def collect(*args: Any, **_: Any) -> Collected:
        return Collected(rankings=(("rig/1/1/1",),), works={"rig/1/1/1": frozenset({"wa"})})

    async def read_chosen(*args: Any, **_: Any) -> list[Passage]:
        return [POOL[0]]

    async def write_parts(*args: Any, **_: Any) -> Written:
        if slow == "write":
            await cut.wait("write")
        sentence = FIRST.model_copy(update={"checks": SentenceChecks(id_ok=True, span_ok=True)})
        return Written(sentences=(PartSentence(part=1, sentence=sentence),), replies=(REPLY,))

    async def opus(*args: Any, **_: Any) -> Any:
        if slow == "check":
            await cut.wait("check")
        return Structured(
            value=CheckOut(verdicts=[VerdictOut(n=1, verdict="supported")]), reply=REPLY
        )

    for name, fake in {
        "plan": plan,
        "collect": collect,
        "read_chosen": read_chosen,
        "write_parts": write_parts,
    }.items():
        monkeypatch.setattr(pipeline, name, fake)
    monkeypatch.setattr(deep_check, "complete_structured", opus)
    return Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works,
        library=object(),  # type: ignore[arg-type]  # read only through the fakes above
        deep=DeepSettings(time_limit_s=0.0),
        deadline_s=DEADLINE,
    )


@pytest.mark.parametrize("slow", ["plan", "write", "check"])
async def test_on_the_deep_path_the_deadline_shows_nothing_unchecked_and_says_busy(
    slow: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    cut = Cancelled()
    events, took = await ask(deep(monkeypatch, cut, slow))
    assert took < SLOW / 2 and cut.steps == [slow]
    assert shown(events) == []  # a check the deadline cut gives no verdict: nothing shown
    done = events[-1]
    assert done.kind == "done" and done.decision is Decision.DECLINED
    assert done.fixed_text == fixed_reply("busy", "en", "Latn")
    assert done.record is not None and done.record.deadline_stage == slow


async def test_with_no_deadline_set_a_slow_step_runs_to_its_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    cut = Cancelled()
    svc = dataclasses.replace(deep(monkeypatch, cut, None), deadline_s=None)
    assert Services(retriever=Retriever(), selector=Selector(), works=works).deadline_s is None

    async def slowish(u: Understanding, **_: Any) -> Planned:
        await asyncio.sleep(DEADLINE * 1.5)  # past what the deadline would allow
        subs = (u.model_copy(update={"forms": QuestionForms(original=QUESTION)}),)
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    monkeypatch.setattr(pipeline, "plan", slowish)
    events, _ = await ask(svc)
    assert events[-1].decision is Decision.ANSWERED and cut.steps == []
    assert events[-1].record is not None and events[-1].record.deadline_stage is None
