"""Audit item 5.3 (b): the pipeline's database reads run off the event loop.

The works table, the named mantra's commentaries, the works that comment on a mantra, the list
lookup and the reference lookup are each a database query in the live service. Run on the event
loop, one slow read stopped every other visitor's answer for as long as it took. Here one
question's read waits until a second question has finished: on the loop it would wait in vain.
Fakes and invented text only."""

from __future__ import annotations

import asyncio
import dataclasses
import threading
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.lists import Listing
from vedic.answer.pipeline import Event, Mode, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.understand import References, UnderstandOut
from vedic.contracts.models import Candidate, Passage, Selection, Understanding
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

PASSAGE = Passage(
    passage_id="p1", record_id="r1", mantra_id="rig/1/1/1", work_id="wa", lang="en", text="x."
)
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


class Waiting:
    """A read that waits until the other question has finished, and says whether it did."""

    def __init__(self) -> None:
        self.other_done = threading.Event()
        self.waited: list[bool] = []

    def wait(self) -> None:
        self.waited.append(self.other_done.wait(3))


class Library:
    def __init__(self, slow: Waiting | None = None) -> None:
        self.slow = slow

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        if self.slow is not None:
            self.slow.wait()
        return [PASSAGE]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        if self.slow is not None:
            self.slow.wait()
        return []


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=PASSAGE, fused_score=1.0)]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=["p1"], can_answer=True)


def model_routes(route: str, monkeypatch: pytest.MonkeyPatch) -> None:
    async def call(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        out = UnderstandOut(
            route=route,
            user_language="en",
            standalone_question="An invented question?",
            devanagari="",
            english="",
            sanskrit_terms=[],
            commentators=[],
            word_asked=None,
            clarify_question=None,
            clarify_options=[],
        )
        return Structured(value=out, reply=REPLY)

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        return
        yield

    monkeypatch.setattr(understand_step, "complete_structured", call)
    monkeypatch.setattr(pipeline, "write", write)


def references(slow: Waiting | None = None) -> Callable[[str], References]:
    def find(text: str) -> References:
        if slow is not None:
            slow.wait()
        if "Rigveda 1.1.1" in text:
            return References(mantra_ids=("rig/1/1/1",), spans=((0, 13),))
        return References()

    return find


def lists(slow: Waiting) -> Callable[[str], Listing | None]:
    def find(text: str) -> Listing | None:
        slow.wait()
        return None

    return find


def works_table(slow: Waiting | None = None) -> Callable[[Sequence[str]], dict[str, WorkNames]]:
    def works(ids: Sequence[str]) -> dict[str, WorkNames]:
        if slow is not None:
            slow.wait()
        return {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}

    return works


def services(slow: Waiting, read: str) -> Services:
    base = Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works_table(),
        find_references=references(),
        library=Library(),
    )
    changes: dict[str, dict[str, Any]] = {
        "works": {"works": works_table(slow)},
        "named_pool": {"library": Library(slow)},
        "coverage": {"library": Library(slow)},
        "find_list": {"find_list": lists(slow)},
        "find_references": {"find_references": references(slow)},
    }
    return dataclasses.replace(base, **changes[read])


CASES = [
    # (the slow read, the question, the model's route, the mode)
    ("works", "Why is the invented lamp kept burning?", "specific", "normal"),
    ("works", "Why is the invented lamp kept burning?", "specific", "passages_only"),
    ("named_pool", "Rigveda 1.1.1", "specific", "normal"),
    ("coverage", "Which works comment on Rigveda 1.1.1 here?", "coverage", "normal"),
    ("find_list", "Why is the invented lamp kept burning?", "specific", "normal"),
    ("find_references", "Why is the invented lamp kept burning?", "specific", "normal"),
]


@pytest.mark.parametrize(("read", "question", "route", "mode"), CASES)
async def test_a_slow_database_read_does_not_hold_up_another_question(
    read: str,
    question: str,
    route: str,
    mode: Mode,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_routes(route, monkeypatch)
    slow = Waiting()
    svc = services(slow, read)

    async def first() -> list[Event]:
        return [e async for e in answer_question(question, request_id="a", services=svc, mode=mode)]

    async def second() -> list[Event]:
        await asyncio.sleep(0.05)  # let the first question reach its slow read
        try:
            return [e async for e in answer_question("Hello", request_id="b", services=svc)]
        finally:
            slow.other_done.set()

    slow_answer, other = await asyncio.gather(first(), second())
    assert other[-1].kind == "done"
    assert slow.waited and all(slow.waited)  # the other question finished while it waited
    assert slow_answer[-1].kind == "done"  # and the slow one still ended whole
