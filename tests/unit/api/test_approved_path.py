"""Audit item 2.1: an approved answer is served as the committee approved it, whole.

The complete path on invented text: a two-part partial answer as the page received it, folded
by the API into ops.ask_log.shown, approved by the review, stored, read back by the store, and
served again by the exact match and by the usual match, through the stream the page reads.
Every marker must still open its own source, each sentence keep its commentator and its part,
and the partial notice must survive, beside the committee's mark.

The served stream is also the recorded stream `approved_partial` of
tests/fixtures/stream_invented_other.jsonl, which the page's tests draw (web/test)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import approved as approved_step
from vedic.answer import understand as understand_step
from vedic.answer.approved import ApprovedAnswer, MatchOut, exact_key
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames
from vedic.answer.understand import UnderstandOut
from vedic.api import demo
from vedic.api.shown import ShownAnswer
from vedic.api.stream import client_event, sse
from vedic.contracts.models import (
    Candidate,
    Decision,
    Selection,
    Understanding,
)
from vedic.llm.gateway import Embeddings, Reply, Structured, Usage
from vedic.llm.testing import temp_gateway
from vedic.ops import approved

QUESTION = demo.APPROVED_QUESTION
SIMILAR = "What do the invented commentators say about the lamp and the river?"
STREAM = "approved_partial"
REFERENCES = demo.APPROVED_REFERENCES
NUMBERS = demo.APPROVED_NUMBERS


def original_events() -> list[Event]:
    """The partial deep answer as the pipeline once streamed it (invented, vedic.api.demo)."""
    return [
        *demo.approved_body_events(),
        Event(kind="done", decision=Decision.PARTIAL, fixed_text=demo.APPROVED_NOTICE),
    ]


def shown_body(events: Sequence[Event], request_id: str) -> dict[str, Any]:
    """What the API keeps in ops.ask_log.shown for these events (vedic.api.app)."""
    drawn = ShownAnswer()
    for event in events:
        drawn.add(client_event(event, request_id))
    return drawn.body()


def stored_row() -> dict[str, Any]:
    """The approved answer as the review stores it from the reported answer."""
    shown = shown_body(original_events(), "req-original")
    asked = {
        "request_id": "req-original",
        "question": QUESTION,
        "language": "en",
        "decision": "partial",
        "shown": shown,
        "earlier": [],
        "record": {"standalone_question": QUESTION},
    }
    values = approved.approved_values(asked, embed_question=lambda q: [1.0, 0.0])
    return {"approved_answer_id": demo.APPROVED_ID, "status": "approved", **values}


class Store:
    def __init__(self, answer: ApprovedAnswer) -> None:
        self.answer = answer

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[ApprovedAnswer, float]]:
        return [(self.answer, 0.99)]

    async def exact(self, key: str, language: str) -> ApprovedAnswer | None:
        return self.answer if key == exact_key(QUESTION) else None


class NoSearch:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        raise AssertionError("an approved answer needs no search")


class NoSelect:
    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection:
        raise AssertionError("an approved answer needs no selector")


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {}


REPLY = Reply(
    call_id="c-invented",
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


def usual_match(monkeypatch: pytest.MonkeyPatch) -> None:
    """The understand call, the embedding and the match check, for the usual match."""

    async def understand_call(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        out = UnderstandOut(
            route="specific",
            user_language="en",
            standalone_question=SIMILAR,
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
        return Embeddings(
            call_id="e-invented",
            model="invented",
            dim=dim,
            vectors=[[1.0, 0.0]],
            input_tokens=None,
            cost_usd=0.0,
            cost_complete=True,
            duration_ms=0,
            attempts=1,
            mode="replay",
        )

    async def match_call(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        return Structured(value=MatchOut(verdict="same"), reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", understand_call)
    monkeypatch.setattr(approved_step, "embed", embed)
    monkeypatch.setattr(approved_step, "complete_structured", match_call)


async def served(question: str, store: Store) -> list[Event]:
    svc = Services(retriever=NoSearch(), selector=NoSelect(), works=works, approved=store)
    return [e async for e in answer_question(question, request_id="req-served", services=svc)]


def visible(events: Sequence[Event], request_id: str) -> list[dict[str, Any]]:
    """The client events the page draws an answer from: no stage lines."""
    out = [client_event(e, request_id) for e in events if e.kind != "stage"]
    return [{"event": c.event, "data": c.data} for c in out]


@pytest.mark.parametrize("question", [QUESTION, SIMILAR], ids=["exact", "usual"])
async def test_an_approved_partial_answer_is_served_whole(
    question: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    usual_match(monkeypatch)
    answer = approved.approved_answer(stored_row())
    assert approved_step.unservable(answer) is None
    events = await served(question, Store(answer))
    got = visible(events, "req-served")
    want = visible(original_events(), "req-served")
    # The same parts, sentences, cited works, references, numbers and related mantras, in order.
    assert got[:-1] == want[:-1]
    done = got[-1]["data"]
    assert done["decision"] == "approved"  # the committee's mark
    assert done["original_decision"] == "partial"  # and the decision it was approved with
    assert done["fixed_text"] == demo.APPROVED_NOTICE  # the notice survives, as shown
    assert done["approved_answer_id"] == demo.APPROVED_ID
    # Every marker opens the original source: each citation's number names its own reference.
    numbers = got[-2]["data"]["reference_numbers"]
    for item in got:
        if item["event"] == "sentence":
            for citation in item["data"]["sentence"]["citations"]:
                ref = REFERENCES[numbers[citation["passage_id"]] - 1]
                assert ref.work_id in item["data"]["works"]
    record = events[-1].record
    assert record is not None
    assert record.decision is Decision.APPROVED and record.approved_decision == "partial"
    assert record.references == tuple(f"{r.mantra_id}|{r.work_id}" for r in REFERENCES)
    assert "event: done" in sse(client_event(events[-1], "req-served"))


async def test_a_served_approved_answer_reported_again_keeps_its_original_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    events = await served(QUESTION, Store(approved.approved_answer(stored_row())))
    shown = shown_body(events, "req-served")
    asked = {
        "request_id": "req-served",
        "question": QUESTION,
        "language": "en",
        "decision": "approved",
        "shown": shown,
        "earlier": [],
        "record": {},
    }
    values = approved.approved_values(asked, embed_question=None)
    assert values["decision"] == "partial"
    again = approved.approved_answer({"approved_answer_id": "aa-again", **values})
    assert approved_step.unservable(again) is None
    assert again.reference_numbers == NUMBERS and again.notice is not None


async def test_the_recorded_stream_for_the_page_is_this_path_s_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    events = await served(QUESTION, Store(approved.approved_answer(stored_row())))
    got = visible(events, demo.REQUEST_ID)
    lines = demo.FIXTURE_OTHER.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line]
    recorded = [{"event": r["event"], "data": r["data"]} for r in rows if r["stream"] == STREAM]
    assert recorded == got
