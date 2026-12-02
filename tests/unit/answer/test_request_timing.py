"""Audit item 6.1: the ask record says where a request's time and money went.

Beside each stage's milliseconds: the time from the request's start to the first sentence and
to the last event, the documents each stage read and their characters, the paid calls and their
retries, the cache-read tokens, and whether a prefetched embedding went unused. Nothing a
visitor sees changes. Replayed and faked calls, invented text."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer import writer
from vedic.answer.pipeline import AskRecord, Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import Candidate, Decision, Passage, Selection, Understanding
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway

QUESTION = "Why is the invented lamp kept burning?"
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
CHARS = sum(len(p.text) for p in POOL)
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}
SEGMENTS: list[CannedSegment] = [
    ("One commentator says ", []),
    ("the lamp burns", [("p1", 0, 1)]),
    (". Another agrees that ", []),
    ("it burns", [("p2", 0, 1)]),
    (".", []),
]


class Retriever:
    def __init__(self) -> None:
        self.prepared = 0

    def prepare(self, question: str) -> None:
        self.prepared += 1

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=["p1", "p2"], can_answer=True)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def understood(route: str = "specific") -> str:
    fields: dict[str, Any] = {
        "route": route,
        "user_language": "en",
        "standalone_question": QUESTION,
        "devanagari": "",
        "english": "",
        "sanskrit_terms": [],
        "commentators": [],
        "word_asked": None,
        "clarify_question": None,
        "clarify_options": [],
    }
    return UnderstandOut(**fields).model_dump_json()


async def ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, route: str = "specific", **changes: Any
) -> tuple[list[Event], Retriever]:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood(route),
        schema=UnderstandOut,
    )
    register_reply(
        env.recordings,
        role=writer.ROLE,
        prompt=writer.PROMPT,
        user=writer.user_message(QUESTION, "en", "Latn"),
        documents=writer.documents_for(POOL, document_titles(POOL, WORKS)),
        segments=SEGMENTS,
    )
    retriever = Retriever()
    svc = Services(retriever=retriever, selector=Selector(), works=works, support_check=False)
    svc = dataclasses.replace(svc, **changes)
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    return events, retriever


async def test_an_answer_records_its_times_reads_and_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events, retriever = await ask(tmp_path, monkeypatch)
    record = events[-1].record
    assert record is not None and events[-1].decision is Decision.ANSWERED
    assert record.ms_to_first_sentence is not None and record.ms_to_end is not None
    assert 0 <= record.ms_to_first_sentence <= record.ms_to_end
    assert record.stage_docs == {"select": 2, "write": 2}
    assert record.stage_chars == {"select": CHARS, "write": CHARS}
    assert record.paid_calls == 2  # understand and the writer
    assert (record.retries, record.cache_read_tokens) == (0, 0)
    assert retriever.prepared == 1 and record.prefetch_discarded is False


async def test_retries_and_cache_reads_are_summed_over_the_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    retried = Reply(
        call_id="c-retried",
        role="understand",
        model="invented",
        prompt="understand.v2",
        prompt_sha="0",
        text="",
        stop_reason="end_turn",
        usage=Usage(input_tokens=10, output_tokens=5, cache_read_tokens=700),
        cost_usd=0.0,
        cost_complete=True,
        duration_ms=0,
        attempts=3,
        mode="replay",
    )

    async def call(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        return Structured(value=UnderstandOut.model_validate_json(understood()), reply=retried)

    monkeypatch.setattr(understand_step, "complete_structured", call)
    events, _ = await ask(tmp_path, monkeypatch)
    record = events[-1].record
    assert record is not None
    assert record.retries == 2 and record.cache_read_tokens >= 700


async def test_a_prefetch_that_no_search_used_is_counted_as_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events, retriever = await ask(tmp_path, monkeypatch, route="out_of_scope")
    record = events[-1].record
    assert retriever.prepared == 1  # the embedding was started beside the understand call
    assert record is not None and record.prefetch_discarded is True
    assert record.ms_to_first_sentence is None and record.ms_to_end is not None


async def test_a_failed_request_still_says_how_long_it_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing recorded: the understand call fails
    svc = Services(retriever=Retriever(), selector=Selector(), works=works)
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    assert events[-1].kind == "error"
    assert events[-1].record is not None and events[-1].record.ms_to_end is not None


def test_an_old_record_without_the_new_fields_still_loads() -> None:
    old = AskRecord(request_id="r", question="q").model_dump(mode="json")
    for name in (
        "ms_to_first_sentence",
        "ms_to_end",
        "stage_docs",
        "stage_chars",
        "paid_calls",
        "retries",
        "cache_read_tokens",
        "prefetch_discarded",
    ):
        old.pop(name)
    loaded = AskRecord.model_validate(old)
    assert loaded.paid_calls == 0 and loaded.ms_to_end is None
