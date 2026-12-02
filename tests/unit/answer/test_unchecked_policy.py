"""Audit item 3.1: the release policy for a sentence the support check gave no verdict.

`unchecked_sentence="withhold"`, the default the lead chose on 2 Dec ("Hold it back"): such a
sentence is never shown; the answer is the checked sentences, marked partial, or a decline when
none is left. `"show"` keeps D-57's rule: a sentence whose check ran out of time or failed is
shown as not checked. The
event stream is read whole, so a withheld sentence cannot appear before the decision. Every way
a verdict goes missing is tried: a time-out, a reply that does not fit, a refusal, a provider
failure, and on the deep path a verdict the checker left out. Replayed and faked calls only."""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import deep_check, pipeline, support, writer
from vedic.answer import understand as understand_step
from vedic.answer.checks import SentenceRules
from vedic.answer.collect import Collected, DeepSettings
from vedic.answer.deep import PartSentence, Written
from vedic.answer.deep_check import CheckOut, VerdictOut
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.planner import Plan, Planned
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.replies import fixed_reply
from vedic.answer.support import SupportOut
from vedic.answer.understand import UnderstandOut
from vedic.contracts.models import (
    Candidate,
    Citation,
    Decision,
    Passage,
    QuestionForms,
    Selection,
    Sentence,
    SentenceChecks,
    Understanding,
)
from vedic.llm.errors import BadOutput, GatewayError, Refused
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
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}
SEGMENTS: list[CannedSegment] = [
    ("One commentator says ", []),
    ("the lamp burns", [("p1", 0, 1)]),
    (". Another agrees that ", []),
    ("it burns", [("p2", 0, 1)]),
    (".", []),
]
FIRST, SECOND = "One commentator says the lamp burns.", "Another agrees that it burns."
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
FAILURES = ("timeout", "malformed", "refused", "provider")


class Retriever:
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


def judged(monkeypatch: pytest.MonkeyPatch, failing: dict[str, str]) -> None:
    """The support check: `failing` maps a sentence's first words to how its check fails."""
    real = support.check_support

    async def quick(sentence: Sentence, titles: Any, **_: Any) -> Any:
        return await real(sentence, titles, time_limit_s=0.05)

    async def call(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        how = next((h for words, h in failing.items() if words in user), None)
        if how == "timeout":
            await asyncio.sleep(1)
        if how == "malformed":
            raise BadOutput("an invented reply that does not fit")
        if how == "refused":
            raise Refused("an invented refusal", call_id="c-refused", cost_usd=0.0)
        if how == "provider":
            raise GatewayError("an invented provider failure")
        return Structured(value=SupportOut(verdict="supported"), reply=REPLY)

    monkeypatch.setattr(pipeline, "check_support", quick)
    monkeypatch.setattr(support, "complete_structured", call)


async def normal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **changes: Any) -> list[Event]:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    register_reply(
        env.recordings,
        role=understand_step.ROLE,
        prompt=understand_step.PROMPT,
        user=understand_step.user_message(QUESTION),
        text=understood(),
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
    svc = dataclasses.replace(
        Services(retriever=Retriever(), selector=Selector(), works=works), **changes
    )
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


def shown(events: Sequence[Event]) -> list[str]:
    return [e.sentence.text for e in events if e.sentence is not None]


def test_holding_back_is_the_default_the_lead_chose_on_2_dec() -> None:
    svc = Services(retriever=Retriever(), selector=Selector(), works=works)
    assert svc.unchecked_sentence == "withhold"


@pytest.mark.parametrize("how", FAILURES)
async def test_with_show_a_sentence_with_no_verdict_is_shown_as_not_checked(
    how: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged(monkeypatch, {"Another agrees": how})
    events = await normal(tmp_path, monkeypatch, unchecked_sentence="show")  # D-57's rule
    assert shown(events) == [FIRST, SECOND]
    assert events[-1].decision is Decision.ANSWERED
    assert events[-1].record is not None
    assert events[-1].record.support == {"supported": 1, "not_checked": 1}


@pytest.mark.parametrize("how", FAILURES)
async def test_withheld_a_sentence_with_no_verdict_never_reaches_the_stream(
    how: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged(monkeypatch, {"Another agrees": how})
    events = await normal(tmp_path, monkeypatch, unchecked_sentence="withhold")
    assert shown(events) == [FIRST]  # read over the whole stream: never shown, not even briefly
    done = events[-1]
    assert done.decision is Decision.PARTIAL  # what is left is qualified
    assert done.fixed_text == fixed_reply("partial", "en", "Latn")
    assert done.record is not None and done.record.dropped == {"unchecked": 1}


async def test_withheld_with_no_verdict_at_all_the_answer_is_a_decline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged(monkeypatch, {"One commentator": "timeout", "Another agrees": "provider"})
    events = await normal(tmp_path, monkeypatch, unchecked_sentence="withhold")
    assert shown(events) == []
    assert events[-1].decision is Decision.DECLINED


async def test_a_measuring_run_with_the_check_off_shows_every_sentence_either_way(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged(monkeypatch, {})
    events = await normal(tmp_path, monkeypatch, unchecked_sentence="withhold", support_check=False)
    assert shown(events) == [FIRST, SECOND]


def test_the_check_itself_still_runs_on_a_sentence_not_yet_checked() -> None:
    # The withhold rule judges a verdict; before the check there is none to judge.
    sentence = Sentence(
        text="One commentator says the lamp burns.",
        citations=[Citation(passage_id="p1", cited_text="x", start_block=0, end_block=1)],
        checks=SentenceChecks(id_ok=True, span_ok=True),
    )
    rules = SentenceRules(
        script="Latn",
        passages={"p1": POOL[0]},
        find=understand_step.no_references,
        withhold_unchecked=True,
    )
    assert rules.dropped_by(sentence, judged=False) is None
    assert rules.dropped_by(sentence) == "unchecked"


# The deep path: Opus gives verdicts for the whole answer at once, and may leave one out.

PART_PASSAGE = POOL[0]


def part_sentence(part: int, text: str) -> PartSentence:
    sentence = Sentence(
        text=text,
        citations=[Citation(passage_id="p1", cited_text="burns", start_block=0, end_block=1)],
        checks=SentenceChecks(id_ok=True, span_ok=True),
    )
    return PartSentence(part=part, sentence=sentence)


async def deep(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **changes: Any) -> list[Event]:
    temp_gateway(tmp_path, monkeypatch.setenv)

    async def understand_call(*args: Any, **kwargs: Any) -> Any:
        return Structured(value=UnderstandOut.model_validate_json(understood("theme")), reply=REPLY)

    async def plan(u: Understanding, **_: Any) -> Planned:
        subs = tuple(
            u.model_copy(update={"standalone_question": q, "forms": QuestionForms(original=q)})
            for q in ("Why does the invented lamp burn?", "Who keeps the invented lamp?")
        )
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    async def collect(*args: Any, **_: Any) -> Collected:
        return Collected(rankings=(("rig/1/1/1",),), works={"rig/1/1/1": frozenset({"wa"})})

    async def read_chosen(*args: Any, **_: Any) -> list[Passage]:
        return [PART_PASSAGE]

    async def write_parts(*args: Any, **_: Any) -> Written:
        return Written(
            sentences=(
                part_sentence(1, "The invented lamp burns."),
                part_sentence(2, "Its keeper is not named here, but it burns."),
            ),
            replies=(REPLY,),
        )

    async def opus(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        verdicts = [VerdictOut(n=1, verdict="supported")]  # sentence 2 got no verdict
        return Structured(value=CheckOut(verdicts=verdicts), reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", understand_call)
    for name, fake in {
        "plan": plan,
        "collect": collect,
        "read_chosen": read_chosen,
        "write_parts": write_parts,
    }.items():
        monkeypatch.setattr(pipeline, name, fake)
    monkeypatch.setattr(deep_check, "complete_structured", opus)
    svc = Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works,
        library=object(),  # type: ignore[arg-type]  # read only through the fakes above
        deep=DeepSettings(time_limit_s=0.0),  # no gap round
    )
    svc = dataclasses.replace(svc, **changes)
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


async def test_with_show_on_the_deep_path_a_verdict_left_out_is_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await deep(tmp_path, monkeypatch, unchecked_sentence="show")
    assert len(shown(events)) == 2 and events[-1].decision is Decision.ANSWERED


async def test_on_the_deep_path_a_verdict_left_out_is_withheld_and_its_part_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = await deep(tmp_path, monkeypatch, unchecked_sentence="withhold")
    assert shown(events) == ["The invented lamp burns."]
    assert [e.part.number for e in events if e.part is not None] == [1]
    assert events[-1].decision is Decision.PARTIAL
    assert events[-1].record is not None and events[-1].record.dropped == {"unchecked": 1}


async def test_by_default_a_sentence_with_no_verdict_is_held_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judged(monkeypatch, {"Another agrees": "timeout"})
    events = await normal(tmp_path, monkeypatch)  # no setting: the lead's default
    assert shown(events) == [FIRST] and events[-1].decision is Decision.PARTIAL
