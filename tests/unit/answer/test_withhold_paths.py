"""3.1 under the lead's default of 2 Dec, "Hold it back": two more paths where a sentence can end
with no support verdict, pinned (session C on 97b0915). On the deep path's gap round, a
sentence the checker gave no verdict never reaches the stream. When the normal writer is cut
off, the sentences already checked are shown with the partial notice, and one with no verdict
is not. Fakes and invented text only."""

from __future__ import annotations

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
from vedic.llm.errors import Truncated
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import temp_gateway

QUESTION = "What do the invented commentaries teach about the lamp?"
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


def cited(text: str, passage_id: str, *, checked: bool = False) -> Sentence:
    block = DOCS[passage_id].blocks[0]
    sentence = Sentence(
        text=text,
        citations=[Citation(passage_id=passage_id, cited_text=block, start_block=0, end_block=1)],
    )
    if checked:  # the deep writer's sentences come with their code checks done
        return sentence.model_copy(update={"checks": SentenceChecks(id_ok=True, span_ok=True)})
    return sentence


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


def shown(events: Sequence[Event]) -> list[str]:
    return [e.sentence.text for e in events if e.sentence is not None]


FIRST_ROUND = "The invented lamp is lit at dawn."
GAP_ROUND = "Its invented keeper is never named."


async def test_a_gap_round_sentence_with_no_verdict_never_reaches_the_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_routes("theme", monkeypatch)
    checks: list[int] = []

    async def plan(u: Understanding, **_: Any) -> Planned:
        subs = tuple(
            u.model_copy(update={"standalone_question": q, "forms": QuestionForms(original=q)})
            for q in ("When is the invented lamp lit?", "Who keeps the invented lamp?")
        )
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    async def collect(*args: Any, **_: Any) -> Collected:
        # Part 2's own search found rig/1/1/2, read only in the gap round.
        return Collected(
            rankings=(("rig/1/1/1",), ("rig/1/1/2",)),
            works={"rig/1/1/1": frozenset({"wa"}), "rig/1/1/2": frozenset({"wa"})},
        )

    reads: list[Sequence[str]] = []

    async def read_chosen(library: Any, chosen: Sequence[str], **_: Any) -> list[Passage]:
        reads.append(chosen)
        if len(reads) == 1:  # the first read had room for part 1's mantra only
            return [POOL[0]]
        return [p for p in POOL if p.mantra_id in chosen]

    async def write_parts(question: str, parts: list[str], read: Any, **_: Any) -> Written:
        if len(parts) == 2:  # the first round: part 2 gets nothing
            sentence = PartSentence(part=1, sentence=cited(FIRST_ROUND, "p1", checked=True))
        else:  # the gap round writes the missing part, numbered 1 here
            sentence = PartSentence(part=1, sentence=cited(GAP_ROUND, "p2", checked=True))
        return Written(sentences=(sentence,), replies=(REPLY,))

    async def opus(role: str, prompt: Any, user: str, schema: Any, **_: Any) -> Any:
        checks.append(1)
        # The first round's sentence is supported; the gap round's gets no verdict.
        verdicts = [VerdictOut(n=1, verdict="supported")] if len(checks) == 1 else []
        return Structured(value=CheckOut(verdicts=verdicts), reply=REPLY)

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
        deep=DeepSettings(time_limit_s=1000.0),  # time enough for the gap round
    )
    assert svc.unchecked_sentence == "withhold"  # the lead's default
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    assert [e.stage.stage for e in events if e.stage and e.stage.status == "done"].count("gap") == 1
    assert len(checks) == 2  # the gap round ran and was checked
    assert shown(events) == [FIRST_ROUND]
    assert all(GAP_ROUND not in e.model_dump_json() for e in events[:-1])  # not even briefly
    assert [e.part.number for e in events if e.part is not None] == [1]
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.record is not None and done.record.dropped == {"unchecked": 1}


FIRST = "One invented commentator says the lamp burns."
SECOND = "Another invented commentator agrees."


async def test_a_cut_off_writer_shows_its_checked_sentences_and_holds_back_the_unchecked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    model_routes("specific", monkeypatch)

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[WriterEvent]:
        yield WriterEvent(kind="sentence", sentence=cited(FIRST, "p1"))
        yield WriterEvent(kind="sentence", sentence=cited(SECOND, "p2"))
        raise Truncated("an invented cut-off", call_id="c-write", cost_usd=0.0)

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        if sentence.text == SECOND:  # its check ran out of time: no verdict
            return Supported(sentence=sentence)
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}), reply=REPLY)

    monkeypatch.setattr(pipeline, "write", write)
    monkeypatch.setattr(pipeline, "check_support", check)
    svc = Services(retriever=Retriever(), selector=Selector(), works=works)
    assert svc.unchecked_sentence == "withhold"  # the lead's default
    events = [e async for e in answer_question(QUESTION, request_id="t", services=svc)]
    assert shown(events) == [FIRST]
    assert all(SECOND not in e.model_dump_json() for e in events[:-1])  # never shown
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.fixed_text == fixed_reply("partial", "en", "Latn")
    assert done.record is not None
    assert done.record.dropped == {"unchecked": 1}
    assert done.record.calls_ended == {"write.Truncated": 1}
