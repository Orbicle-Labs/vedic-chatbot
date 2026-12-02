"""The operating modes as one decision table (docs/RUNBOOK.md sections 2 and 3, audit item 2.2).

Each row is a mode, the budget (may_pay False is the day past the cap), and a kind of question.
It says what the visitor gets and every call the question makes, paid or free. Every model call
goes through a spy, and the gateway's call log must stay empty, so a paid call the table does
not name cannot pass unseen. Fakes and invented text only.

    normal         as today: approved answers first (D-64), code's routes, the model's paths
    approved_only  an approved answer for the question, else the fixed `limited` reply. A list
                   by code is given, as in normal mode: it uses no model and costs nothing
                   (the lead's decision of 2 Dec, "Give lists"), past the cap too
    passages_only  the library's passages as stored, or a list by code; never an approved
                   answer, which is a written answer
    off            the fixed `busy` reply, nothing called (the API answers 503 before this)
    past the cap   no paid call in any mode: normal is served as approved_only, with the exact
                   match only (D-62)

A follow-up in a mode without the understand model has no stand-alone form, so it is never
matched, by its words or by its vector: the reason the exact match skips it in normal mode.
"""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import approved as approved_step
from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.approved import ApprovedAnswer, MatchOut, exact_key
from vedic.answer.collect import DeepSettings
from vedic.answer.lists import Listing, ListRow
from vedic.answer.pipeline import Event, Mode, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.replies import FixedKind, fixed_reply
from vedic.answer.understand import References, Turn, UnderstandOut
from vedic.contracts.models import (
    Candidate,
    Decision,
    Passage,
    Selection,
    Sentence,
    Understanding,
)
from vedic.llm.gateway import Embeddings, Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

EXACT = "Why is the invented lamp kept burning?"
SEMANTIC = "Why does the invented lamp keep burning?"
LIST = "Which mantras have the deity Testadeva?"
REFERENCE = "Rigveda 1.1.1"
FOLLOW_UP = "And what about its colour?"
PLAIN = "What does the invented flame stand for?"
GREETING = "Hello"
EARLIER = (Turn(question=PLAIN, answer="An earlier invented answer."),)

STORED = ApprovedAnswer(
    approved_answer_id="aa-table",
    question=EXACT,
    language="en",
    sentences=(Sentence(text="An invented approved sentence."),),
)
POOL = [
    Passage(
        passage_id=f"p{n}",
        record_id=f"r{n}",
        mantra_id=f"rig/1/1/{n}",
        work_id="wa",
        lang="en",
        text=f"Invented passage {n}.",
    )
    for n in range(2, 5)
]
REPLY = Reply(
    call_id="c-spy",
    role="spy",
    model="spy",
    prompt="spy",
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


class Spy:
    """Every call a question makes, in order."""

    def __init__(self) -> None:
        self.calls: list[str] = []


def standalone(question: str) -> str:
    return "What is the colour of the invented lamp?" if question == FOLLOW_UP else question


def install(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    """The model calls of understand and of the approved match, the deep path, as spies."""

    async def understand_call(
        role: str, prompt: Any, user: str, schema: Any, **_: Any
    ) -> Structured[UnderstandOut]:
        spy.calls.append("understand")
        asked = next(q for q in (EXACT, SEMANTIC, FOLLOW_UP, PLAIN, LIST) if q in user)
        out = UnderstandOut(
            route="specific",
            user_language="en",
            standalone_question=standalone(asked),
            devanagari="",
            english="",
            sanskrit_terms=[],
            commentators=[],
            word_asked=None,
            clarify_question=None,
            clarify_options=[],
        )
        return Structured(value=out, reply=REPLY)

    async def embed(texts: Sequence[str], *, dim: int, **_: Any) -> Embeddings:
        spy.calls.append("embed")
        near = 1.0 if SEMANTIC in texts[0] else 0.0
        return Embeddings(
            call_id="e-spy",
            model="spy",
            dim=dim,
            vectors=[[near]],
            input_tokens=None,
            cost_usd=0.0,
            cost_complete=True,
            duration_ms=0,
            attempts=1,
            mode="replay",
        )

    async def match_call(
        role: str, prompt: Any, user: str, schema: Any, **_: Any
    ) -> Structured[MatchOut]:
        spy.calls.append("approved_match")
        return Structured(value=MatchOut(verdict="same"), reply=REPLY)

    async def deep(
        run: Any, services: Services, u: Understanding, settings: Any, library: Any
    ) -> AsyncIterator[Event]:
        spy.calls.append("deep")
        yield run.done(Decision.ANSWERED, text="deep")

    monkeypatch.setattr(understand_step, "complete_structured", understand_call)
    monkeypatch.setattr(approved_step, "embed", embed)
    monkeypatch.setattr(approved_step, "complete_structured", match_call)
    monkeypatch.setattr(pipeline, "_deep", deep)


class Store:
    def __init__(self, spy: Spy) -> None:
        self.spy = spy

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        self.spy.calls.append("nearest")
        return [(STORED, 0.99)] if vector[0] == 1.0 else []

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        self.spy.calls.append("exact")
        return STORED if key == exact_key(EXACT) and language == "en" else None


class Retriever:
    def __init__(self, spy: Spy) -> None:
        self.spy = spy

    def prepare(self, question: str) -> None:  # the dense arm's query embedding, paid
        self.spy.calls.append("prefetch")

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        self.spy.calls.append("search")
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    def __init__(self, spy: Spy) -> None:
        self.spy = spy

    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        self.spy.calls.append("select")
        return Selection(passage_ids=[], can_answer=False)


class Library:
    def __init__(self, spy: Spy) -> None:
        self.spy = spy

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        self.spy.calls.append("library")
        return list(POOL)

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return []


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}


def find_references(question: str) -> References:
    at = question.find(REFERENCE)
    if at < 0:
        return References()
    return References(
        mantra_ids=("rig/1/1/1",), spans=((at, at + len(REFERENCE)),), groups=(("rig/1/1/1",),)
    )


def find_list(question: str) -> Listing | None:
    if "Testadeva" not in question:
        return None
    return Listing(kind="deity", rows=(ListRow(name="Testadeva", mantra_ids=("rig/1/1/1",)),))


def services(spy: Spy) -> Services:
    return Services(
        retriever=Retriever(spy),
        selector=Selector(spy),
        works=works,
        find_references=find_references,
        find_list=find_list,
        library=Library(spy),
        approved=Store(spy),
        deep=DeepSettings(),
    )


# A kind of question -> the question, earlier turns, the detailed button.
KINDS: dict[str, tuple[str, tuple[Turn, ...], bool]] = {
    "exact": (EXACT, (), False),
    "semantic": (SEMANTIC, (), False),
    "list": (LIST, (), False),
    "reference": (REFERENCE, (), False),
    "follow_up": (FOLLOW_UP, EARLIER, False),
    "detailed": (PLAIN, (), True),
    "plain": (PLAIN, (), False),
    "greeting": (GREETING, (), False),
}

# What the visitor gets: "approved", "list", "passages", "deep", or a fixed reply's kind.
FIXED: tuple[FixedKind, ...] = (
    "limited",
    "busy",
    "greeting",
    "not_found",
    "not_found_related",
    "passages_only",
)
PAID = frozenset({"understand", "embed", "approved_match", "prefetch", "search", "select", "deep"})

# Calls in normal mode, may_pay True. Every other row is written out below.
NORMAL = {
    "exact": ("approved", ["exact"]),
    "semantic": (
        "approved",
        ["exact", "prefetch", "understand", "embed", "nearest", "approved_match"],
    ),
    "list": ("list", []),
    "reference": ("not_found_related", ["exact", "embed", "nearest", "library", "select"]),
    "follow_up": (
        "not_found_related",
        ["prefetch", "understand", "embed", "nearest", "search", "select"],
    ),
    "detailed": ("deep", ["prefetch", "understand", "deep"]),
    "plain": (
        "not_found_related",
        ["exact", "prefetch", "understand", "embed", "nearest", "search", "select"],
    ),
    "greeting": ("greeting", []),
}
# approved_only with a paid match allowed (a person set the mode).
APPROVED_ONLY = {
    "exact": ("approved", ["exact"]),
    "semantic": ("approved", ["exact", "embed", "nearest", "approved_match"]),
    "list": ("list", []),  # the lead's decision of 2 Dec: a list by code, no call
    "reference": ("limited", ["exact", "embed", "nearest"]),
    "follow_up": ("limited", []),
    "detailed": ("limited", []),
    "plain": ("limited", ["exact", "embed", "nearest"]),
    "greeting": ("greeting", []),
}
# Past the cap: the exact match only, in normal and approved_only alike.
CAPPED = {
    "exact": ("approved", ["exact"]),
    "semantic": ("limited", ["exact"]),
    "list": ("list", []),  # past the cap too, with no call
    "reference": ("limited", ["exact"]),
    "follow_up": ("limited", []),
    "detailed": ("limited", []),
    "plain": ("limited", ["exact"]),
    "greeting": ("greeting", []),
}
# passages_only, with or without the budget: search's paid arm is the gateway's to refuse.
PASSAGES_ONLY = {
    "exact": ("passages", ["search"]),
    "semantic": ("passages", ["search"]),
    "list": ("list", []),
    "reference": ("passages", ["library"]),
    "follow_up": ("passages", ["search"]),
    "detailed": ("passages", ["search"]),
    "plain": ("passages", ["search"]),
    "greeting": ("greeting", []),
}
OFF: dict[str, tuple[str, list[str]]] = {kind: ("busy", []) for kind in KINDS}

TABLE: dict[tuple[Mode, bool], dict[str, tuple[str, list[str]]]] = {
    ("normal", True): NORMAL,
    ("normal", False): CAPPED,
    ("approved_only", True): APPROVED_ONLY,
    ("approved_only", False): CAPPED,
    ("passages_only", True): PASSAGES_ONLY,
    ("passages_only", False): PASSAGES_ONLY,
    ("off", True): OFF,
    ("off", False): OFF,
}
ROWS = [
    (mode, may_pay, kind, *TABLE[(mode, may_pay)][kind])
    for (mode, may_pay) in TABLE
    for kind in KINDS
]


def outcome(events: Sequence[Event]) -> str:
    kinds = [e.kind for e in events]
    done = events[-1]
    if done.kind == "error":
        return "error"
    if "passages" in kinds:
        return "passages"
    if "list" in kinds:
        return "list"
    if done.decision is Decision.APPROVED:
        return "approved"
    if done.fixed_text == "deep":
        return "deep"
    for kind in FIXED:
        if done.fixed_text == fixed_reply(kind, "en", "Latn"):
            return kind
    return f"unknown: {done.decision} {done.fixed_text!r}"


@pytest.mark.parametrize(("mode", "may_pay", "kind", "shown", "calls"), ROWS)
async def test_each_mode_gives_what_the_runbook_promises_with_only_the_calls_it_allows(
    mode: Mode,
    may_pay: bool,
    kind: str,
    shown: str,
    calls: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)  # nothing recorded: any real call fails
    spy = Spy()
    install(spy, monkeypatch)
    question, earlier, detailed = KINDS[kind]
    events = [
        e
        async for e in answer_question(
            question,
            request_id="t",
            services=services(spy),
            earlier=earlier,
            mode=mode,
            may_pay=may_pay,
            detailed=detailed,
        )
    ]
    assert (outcome(events), spy.calls) == (shown, calls)
    if mode == "passages_only":
        assert not PAID & set(spy.calls) - {"search"}  # no model call; search may embed
    elif not may_pay:
        assert not PAID & set(spy.calls)  # an exhausted budget permits no paid call
    # Every call went through a spy: the gateway itself was never reached.
    assert not env.ledger.exists() or env.ledger.read_text(encoding="utf-8") == ""
    record = events[-1].record
    assert record is not None and record.may_pay is may_pay


async def test_an_approved_answer_is_never_shown_in_passages_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    spy = Spy()
    install(spy, monkeypatch)
    events = [
        e
        async for e in answer_question(
            EXACT, request_id="t", services=services(spy), mode="passages_only"
        )
    ]
    assert not any(e.kind == "sentence" for e in events)
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.answer is not None and done.answer.approved_answer_id is None
    assert done.record is not None and done.record.approved_by is None


@pytest.mark.parametrize("may_pay", [True, False])
async def test_a_list_is_given_in_approved_only_and_past_the_cap_with_no_call(
    may_pay: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The lead's decision of 2 Dec, "Give lists": a list uses no model and costs nothing.
    temp_gateway(tmp_path, monkeypatch.setenv)
    spy = Spy()
    install(spy, monkeypatch)
    svc = dataclasses.replace(services(spy), approved=None)  # no store at all
    events = [
        e
        async for e in answer_question(
            LIST, request_id="t", services=svc, mode="approved_only", may_pay=may_pay
        )
    ]
    assert [e.kind for e in events if e.kind != "stage"] == ["list", "done"]
    assert events[-1].decision is Decision.ANSWERED
    assert spy.calls == []
