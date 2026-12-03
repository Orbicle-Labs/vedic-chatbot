"""M2, the lead's answer of 3 Dec: a deep answer shown part by part. With
`DeepSettings.show="by_part"` each part goes to its check as the writer leaves it, and is shown
when that check is done and every part before it is shown or empty. `whole`, today's, stays the
default until a paired run has measured the time and the cost. Fakes and invented text only.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.checks import SentenceRules
from vedic.answer.collect import Collected, DeepSettings
from vedic.answer.deep import PartSentence
from vedic.answer.deep_writer import DeepEvent
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.planner import Plan, Planned
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.understand import UnderstandOut
from vedic.answer.writer import documents_for
from vedic.contracts.models import (
    Candidate,
    Citation,
    Decision,
    Passage,
    QuestionForms,
    Selection,
    Sentence,
    Support,
    Understanding,
)
from vedic.llm import CallEnded, Reply
from vedic.llm.gateway import Structured, Usage
from vedic.llm.testing import temp_gateway

QUESTION = "What do the invented commentaries teach about the invented lamp?"
MANTRAS = ("rig/1/1/1", "rig/1/1/2", "rig/1/1/3")
POOL = [
    Passage(
        passage_id=f"p{n}",
        record_id=f"r{n}",
        mantra_id=MANTRAS[n - 1],
        work_id="wa",
        lang="en",
        text=f"The invented lamp {n} burns. It is kept by an invented keeper.",
    )
    for n in (1, 2, 3)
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


def cited(text: str, part: int) -> Sentence:
    pid = f"p{part}"
    block = DOCS[pid].blocks[0]
    citation = Citation(passage_id=pid, cited_text=block, start_block=0, end_block=1)
    return Sentence(text=text, citations=[citation])


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=[p.passage_id for p in POOL], can_answer=True)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def setup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    writing: list[tuple[int, str] | str],
    *,
    unsupported: frozenset[str] = frozenset(),
    log: list[str] | None = None,
) -> Services:
    """The deep path with fakes. `writing` is what the writer streams: (part, text) for a
    sentence, or "NOT_IN_PASSAGES" for its end signal. `unsupported` sentences fail the check."""
    temp_gateway(tmp_path, monkeypatch.setenv)
    log = log if log is not None else []

    async def understand_call(
        role: str, prompt: Any, user: str, schema: type[Any], **_: Any
    ) -> Any:
        value = UnderstandOut(
            route="theme",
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
        return Structured(value=value, reply=REPLY)

    async def plan(u: Understanding, **_: Any) -> Planned:
        subs = tuple(
            u.model_copy(update={"standalone_question": q, "forms": QuestionForms(original=q)})
            for q in ("When is it lit?", "Who keeps it?", "Why does it burn?")
        )
        return Planned(plan=Plan(sub_questions=subs), reply=REPLY)

    async def collect(*args: Any, **_: Any) -> Collected:
        return Collected(
            rankings=tuple((m,) for m in MANTRAS), works={m: frozenset({"wa"}) for m in MANTRAS}
        )

    async def read_chosen(library: Any, chosen: Sequence[str], **_: Any) -> list[Passage]:
        return [p for p in POOL if p.mantra_id in chosen]

    async def write_deep(*args: Any, **_: Any) -> AsyncIterator[DeepEvent]:
        not_in = False
        for step in writing:
            if step == "NOT_IN_PASSAGES":
                not_in = True
                continue
            assert isinstance(step, tuple)
            part, text = step
            log.append(f"wrote {part}")
            yield DeepEvent(kind="sentence", part=part, sentence=cited(text, part))
            for _ in range(5):  # the real stream gives the loop its turn between sentences
                await asyncio.sleep(0)
        yield DeepEvent(kind="done", reply=REPLY, not_in_passages=not_in)

    async def check_parts(
        written: Sequence[PartSentence], titles: Any, rules: SentenceRules
    ) -> tuple[list[PartSentence], tuple[Reply, ...], tuple[CallEnded, ...]]:
        log.append(f"checked {sorted({w.part for w in written})}")
        out = []
        for w in written:
            support = Support.NOT_SUPPORTED if w.sentence.text in unsupported else Support.SUPPORTED
            checks = w.sentence.checks.model_copy(update={"support": support})
            out.append(
                PartSentence(part=w.part, sentence=w.sentence.model_copy(update={"checks": checks}))
            )
        return out, (REPLY,), ()

    monkeypatch.setattr(understand_step, "complete_structured", understand_call)
    for name, fake in {
        "plan": plan,
        "collect": collect,
        "read_chosen": read_chosen,
        "write_deep": write_deep,
        "check_parts": check_parts,
    }.items():
        monkeypatch.setattr(pipeline, name, fake)
    return Services(
        retriever=Retriever(),
        selector=Selector(),
        works=works,
        library=object(),  # type: ignore[arg-type]  # read only through the fakes above
        deep=DeepSettings(show="by_part", time_limit_s=0.0),  # no gap round here
    )


async def ask(svc: Services, log: list[str] | None = None) -> list[Event]:
    events = []
    async for event in answer_question(QUESTION, request_id="t", services=svc):
        if log is not None and event.part is not None:
            log.append(f"shown {event.part.number}")
        events.append(event)
    return events


def drawn(events: Sequence[Event]) -> list[tuple[str, int | str]]:
    """The page's view: each part heading by number, each sentence by its text."""
    out: list[tuple[str, int | str]] = []
    for e in events:
        if e.part is not None:
            out.append(("part", e.part.number))
        elif e.sentence is not None:
            out.append(("sentence", e.sentence.text))
    return out


def test_whole_stays_the_default() -> None:
    assert DeepSettings().show == "whole"


async def test_each_part_is_shown_as_its_check_is_done_before_the_writer_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log: list[str] = []
    writing: list[tuple[int, str] | str] = [
        (1, "It is lit at dawn."),
        (1, "It is lit again at dusk."),
        (2, "An invented keeper keeps it."),
        (3, "It burns for the invented keeper."),
    ]
    svc = setup(monkeypatch, tmp_path, writing, log=log)
    events = await ask(svc, log)
    assert drawn(events) == [
        ("part", 1),
        ("sentence", "It is lit at dawn."),
        ("sentence", "It is lit again at dusk."),
        ("part", 2),
        ("sentence", "An invented keeper keeps it."),
        ("part", 3),
        ("sentence", "It burns for the invented keeper."),
    ]
    # Part 1 went to its check when the writer left it, and was shown before part 3 was written.
    assert log.index("checked [1]") < log.index("wrote 3")
    assert log.index("shown 1") < log.index("wrote 3")
    assert log.count("checked [1]") == log.count("checked [2]") == log.count("checked [3]") == 1
    done = events[-1]
    assert done.decision is Decision.ANSWERED
    assert done.record is not None and sorted(done.record.part_ms) == [1, 2, 3]
    assert done.record.part_ms[1] <= done.record.part_ms[2] <= done.record.part_ms[3]


async def test_an_empty_part_is_never_drawn_and_makes_the_answer_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = setup(
        monkeypatch, tmp_path, [(1, "It is lit at dawn."), (3, "It burns for the invented keeper.")]
    )
    events = await ask(svc)
    assert [x for x in drawn(events) if x[0] == "part"] == [("part", 1), ("part", 3)]
    assert events[-1].decision is Decision.PARTIAL


async def test_a_part_whose_sentences_all_fail_their_check_is_not_drawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writing: list[tuple[int, str] | str] = [
        (1, "It is lit at dawn."),
        (2, "An invented keeper keeps it."),
        (3, "It burns for the invented keeper."),
    ]
    svc = setup(
        monkeypatch, tmp_path, writing, unsupported=frozenset({"An invented keeper keeps it."})
    )
    events = await ask(svc)
    assert [x for x in drawn(events) if x[0] == "part"] == [("part", 1), ("part", 3)]
    assert "An invented keeper keeps it." not in [x[1] for x in drawn(events)]
    done = events[-1]
    assert done.decision is Decision.PARTIAL
    assert done.record is not None and done.record.dropped.get("support") == 1


async def test_a_sentence_for_a_part_already_checked_is_never_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writing: list[tuple[int, str] | str] = [
        (1, "It is lit at dawn."),
        (2, "An invented keeper keeps it."),
        (1, "It is lit again at dusk."),  # the writer went back to part 1
        (3, "It burns for the invented keeper."),
    ]
    svc = setup(monkeypatch, tmp_path, writing)
    events = await ask(svc)
    assert "It is lit again at dusk." not in [x[1] for x in drawn(events)]
    done = events[-1]
    assert done.record is not None and done.record.dropped.get("late_part") == 1
    assert done.record.sentences_written == 4


async def test_once_a_part_is_shown_the_answer_is_not_declined(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The writer's "not in the passages" comes at its end, after part 1 is on the page.
    svc = setup(monkeypatch, tmp_path, [(1, "It is lit at dawn."), "NOT_IN_PASSAGES"])
    events = await ask(svc)
    assert ("part", 1) in drawn(events)
    assert events[-1].decision is Decision.PARTIAL


async def test_the_gap_round_fills_an_empty_part_and_shows_it_after_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first read had room for parts 1 and 3 only; the gap round reads part 2's mantra and
    # writes part 2, which then comes last, under its own heading (the page allows any order).
    writing: list[tuple[int, str] | str] = [
        (1, "It is lit at dawn."),
        (3, "It burns for the invented keeper."),
    ]
    svc = setup(monkeypatch, tmp_path, writing)
    reads: list[Sequence[str]] = []

    async def read_chosen(library: Any, chosen: Sequence[str], **_: Any) -> list[Passage]:
        reads.append(chosen)
        if len(reads) == 1:
            return [POOL[0], POOL[2]]
        return [p for p in POOL if p.mantra_id in chosen]

    async def write_parts(question: str, parts: list[str], read: Any, **_: Any) -> Any:
        from vedic.answer.deep import Written

        sentence = PartSentence(part=1, sentence=cited("An invented keeper keeps it.", 2))
        checks = sentence.sentence.checks.model_copy(update={"id_ok": True, "span_ok": True})
        checked = sentence.model_copy(
            update={"sentence": sentence.sentence.model_copy(update={"checks": checks})}
        )
        return Written(sentences=(checked,), replies=(REPLY,))

    monkeypatch.setattr(pipeline, "read_chosen", read_chosen)
    monkeypatch.setattr(pipeline, "write_parts", write_parts)
    svc = Services(
        retriever=svc.retriever,
        selector=svc.selector,
        works=svc.works,
        library=svc.library,
        deep=DeepSettings(show="by_part", time_limit_s=1000.0),  # time for the gap round
    )
    events = await ask(svc)
    assert [x for x in drawn(events) if x[0] == "part"] == [("part", 1), ("part", 3), ("part", 2)]
    assert ("sentence", "An invented keeper keeps it.") in drawn(events)
    assert events[-1].decision is Decision.ANSWERED
    assert events[-1].record is not None and sorted(events[-1].record.part_ms) == [1, 2, 3]


async def test_when_nothing_passes_the_answer_is_declined_as_on_the_whole_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writing: list[tuple[int, str] | str] = [(1, "It is lit at dawn.")]
    svc = setup(monkeypatch, tmp_path, writing, unsupported=frozenset({"It is lit at dawn."}))
    events = await ask(svc)
    assert drawn(events) == []
    assert events[-1].decision is Decision.DECLINED
