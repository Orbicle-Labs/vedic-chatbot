"""Audit item 3.3: the pipeline handles a failed selector as a failure, not as a choice.

`Services.selector_failure` says what a `SelectorFailure` does. partial, the default the lead
chose on 2 Dec: the pool's first passages go to the writer, and the answer is partial at most.
write: the same, as answerable, the behaviour before. decline: the question is declined, with
the mantras search found as related. Whichever applies, the record names the failure in
`calls_ended` ("select.<kind>") and counts a paid call that ended. The selector's doubt (a valid
reply that keeps passages but says they cannot answer) keeps its own policy, `selector_doubt`.
Replayed calls, invented text."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import understand as understand_step
from vedic.answer import writer
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.replies import fixed_reply
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import Candidate, Decision, Passage, Selection, Understanding
from vedic.llm.errors import Truncated
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway
from vedic.search.select import SelectorFailure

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
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}
SEGMENTS: list[CannedSegment] = [
    ("One commentator says ", []),
    ("the lamp burns", [("p1", 0, 1)]),
    (". Another agrees that ", []),
    ("it burns", [("p2", 0, 1)]),
    (".", []),
]
FAILED = SelectorFailure(
    passage_ids=["p1", "p2"],
    can_answer=True,
    failure="Truncated",
    ended=Truncated("cut off", call_id="c-select", cost_usd=0.001),
)
DOUBT = Selection(passage_ids=["p1", "p2"], can_answer=False, missing="the invented wick")


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    def __init__(self, selection: Selection) -> None:
        self.selection = selection

    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return self.selection


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    fields: dict[str, Any] = {
        "route": "specific",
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
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=UnderstandOut(**fields).model_dump_json(),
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


async def ask(selection: Selection, **changes: Any) -> list[Event]:
    svc = Services(
        retriever=Retriever(),
        selector=Selector(selection),
        works=works,
        support_check=False,
    )
    svc = dataclasses.replace(svc, **changes)
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


@pytest.mark.parametrize(
    ("policy", "decision", "shown"),
    [
        ("write", Decision.ANSWERED, 2),  # today's behaviour, now named in the record
        ("partial", Decision.PARTIAL, 2),
        ("decline", Decision.DECLINED, 0),
    ],
)
async def test_a_failed_selector_has_an_outcome_of_its_own(
    policy: str, decision: Decision, shown: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)
    events = await ask(FAILED, selector_failure=policy)
    done = events[-1]
    assert done.decision is decision
    assert len([e for e in events if e.kind == "sentence"]) == shown
    record = done.record
    assert record is not None
    assert record.calls_ended == {"select.Truncated": 1}
    assert "c-select" in record.call_ids  # the cut-off call was paid for
    if decision is Decision.DECLINED:
        assert done.fixed_text == fixed_reply("not_found_related", "en", "Latn")
        assert record.sentences_written == 0  # the writer was never called


def test_partial_is_the_default_the_lead_chose_on_2_dec() -> None:
    svc = Services(retriever=Retriever(), selector=Selector(DOUBT), works=works)
    assert svc.selector_failure == "partial" and svc.selector_doubt == "decline"


async def test_by_default_a_failed_selector_gives_a_partial_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)
    events = await ask(FAILED)  # no setting: the lead's default
    assert events[-1].decision is Decision.PARTIAL
    assert events[-1].fixed_text == fixed_reply("partial", "en", "Latn")


async def test_the_selector_s_doubt_keeps_its_own_policy_and_is_no_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)
    for failure in ("write", "decline"):
        events = await ask(DOUBT, selector_failure=failure)  # the doubt policy is decline
        done = events[-1]
        assert done.decision is Decision.DECLINED
        assert done.record is not None and done.record.calls_ended == {}
    written = await ask(DOUBT, selector_doubt="write")
    assert written[-1].decision is Decision.PARTIAL  # doubt=write: partial at most, as measured


@pytest.mark.parametrize("doubt_policy", ["decline", "write"])
async def test_the_record_says_the_selector_doubted_whatever_the_doubt_policy_did(
    doubt_policy: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The paired measure of 5 Dec reads a `write` run's doubted questions from this field."""
    replay(tmp_path, monkeypatch)
    done = (await ask(DOUBT, selector_doubt=doubt_policy))[-1]
    assert done.record is not None and done.record.selector_doubted is True


async def test_the_record_says_whether_the_selector_named_a_missing_part_never_what(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B on #363: yes or no only. The words of `missing` never reach the record, and the
    answer is the same as with no part named."""
    replay(tmp_path, monkeypatch)
    named = await ask(DOUBT, selector_doubt="write")
    unnamed = await ask(DOUBT.model_copy(update={"missing": None}), selector_doubt="write")
    blank = await ask(DOUBT.model_copy(update={"missing": "  "}), selector_doubt="write")
    assert named[-1].record is not None and named[-1].record.selector_missing is True
    assert unnamed[-1].record is not None and unnamed[-1].record.selector_missing is False
    assert blank[-1].record is not None and blank[-1].record.selector_missing is False
    assert "invented wick" not in named[-1].record.model_dump_json()
    shown = [[e.sentence for e in events if e.kind == "sentence"] for events in (named, unnamed)]
    assert shown[0] == shown[1] and named[-1].decision is unnamed[-1].decision
    failed = (await ask(FAILED.model_copy(update={"missing": "the invented wick"})))[-1]
    assert failed.record is not None and failed.record.selector_missing is False


async def test_a_failed_selector_or_a_confident_one_is_not_a_doubt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replay(tmp_path, monkeypatch)
    confident = Selection(passage_ids=["p1", "p2"], can_answer=True)
    unsure_failure = FAILED.model_copy(update={"can_answer": False})
    kept_nothing = Selection(passage_ids=[], can_answer=False, missing="the invented wick")
    for selection in (FAILED, unsure_failure, confident, kept_nothing):
        done = (await ask(selection, selector_doubt="write"))[-1]
        assert done.record is not None and done.record.selector_doubted is False
