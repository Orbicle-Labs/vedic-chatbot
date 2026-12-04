"""M1, #137: the line of named mantras above an answer. The lead chose the accented text, and the
plain text for the Yajurveda, shown exactly as stored. Session X draws it from the `mantra`
event, which comes once, before search and before anything is shown. Invented text only."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer import understand as understand_step
from vedic.answer.mantra_line import MantraLine, mantra_lines, shown_text
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.references import WorkNames, document_titles
from vedic.answer.support import Supported
from vedic.answer.understand import References
from vedic.answer.writer import WriterEvent, documents_for
from vedic.contracts.models import (
    Candidate,
    Citation,
    Decision,
    Passage,
    Selection,
    Sentence,
    Support,
    Understanding,
)
from vedic.llm.gateway import Reply, Structured, Usage
from vedic.llm.testing import temp_gateway


@dataclass(frozen=True)
class Row:
    veda: str
    text: str
    text_accented: str


# Invented syllables that stand in no mantra, with invented accent marks.
ROWS = {
    "rig/1/1/1": Row("rig", "कखगो घङचो", "क॒खगो॑ घ॒ङचो॑"),
    "rig/1/1/2": Row("rig", "छजझो ञटठो", "छ॒जझो॑ ञ॒टठो॑"),
    "yajur/1/1": Row("yajur", "डढणो तथदो", "ड॒ढणो॑ त॒थदो॑"),
    "sama/9": Row("sama", "धनपो फबभो", ""),
}
QUESTION = "Rigveda 1.1.1"
POOL = [
    Passage(
        passage_id="p1",
        record_id="r1",
        mantra_id="rig/1/1/1",
        work_id="wa",
        lang="en",
        text="An invented commentary on the invented lamp. It burns at dawn.",
    )
]
WORKS = {"wa": WorkNames(work_id="wa", title="An Invented Commentary")}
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


def texts(ids: Sequence[str]) -> dict[str, Row]:
    return {i: ROWS[i] for i in ids if i in ROWS}


# The rule.


def test_the_line_shows_the_accented_text_and_the_plain_text_for_the_yajurveda() -> None:
    assert shown_text(ROWS["rig/1/1/1"]) == ROWS["rig/1/1/1"].text_accented
    assert shown_text(ROWS["yajur/1/1"]) == ROWS["yajur/1/1"].text  # the lead's answer on #137
    assert shown_text(ROWS["sama/9"]) == ROWS["sama/9"].text  # no accented text stored


def test_lines_keep_the_order_named_once_each_with_a_code_built_reference() -> None:
    ids = ["rig/1/1/2", "rig/1/1/1", "rig/1/1/2", "rig/9/9/9"]
    lines = mantra_lines(ids, texts(ids), script="Latn")
    assert [line.mantra_id for line in lines] == ["rig/1/1/2", "rig/1/1/1"]  # 9.9.9 not held
    assert lines[0] == MantraLine(
        mantra_id="rig/1/1/2", display="Rigveda 1.1.2", text=ROWS["rig/1/1/2"].text_accented
    )
    assert mantra_lines(["rig/1/1/1"], texts(["rig/1/1/1"]), script="Deva")[0].display.startswith(
        "ऋग्वेद"
    )


# The stream.


class Library:
    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]:
        return [p for p in POOL if p.mantra_id in mantra_ids]

    def works_of(self, mantra_id: str) -> list[WorkNames]:
        return list(WORKS.values())


class Retriever:
    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        return [Candidate(passage=p, fused_score=1.0) for p in POOL]


class Selector:
    async def select(self, u: Understanding, candidates: Sequence[Candidate]) -> Selection:
        return Selection(passage_ids=["p1"], can_answer=True)


def works(ids: Sequence[str]) -> dict[str, WorkNames]:
    return {i: WORKS[i] for i in ids if i in WORKS}


def names(*mantra_ids: str) -> Any:
    def find(text: str) -> References:
        found = "Rigveda" in text
        span = ((text.index("Rigveda"), len(text)),) if found else ()
        return References(mantra_ids=mantra_ids if found else (), spans=span)

    return find


def writes(monkeypatch: pytest.MonkeyPatch) -> None:
    docs = {d.passage_id: d for d in documents_for(POOL, document_titles(POOL, WORKS))}

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[WriterEvent]:
        cite = Citation(
            passage_id="p1", cited_text=docs["p1"].blocks[0], start_block=0, end_block=1
        )
        yield WriterEvent(kind="sentence", sentence=Sentence(text="It burns.", citations=[cite]))
        yield WriterEvent(kind="done", reply=REPLY)

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}), reply=REPLY)

    monkeypatch.setattr(pipeline, "write", write)
    monkeypatch.setattr(pipeline, "check_support", check)


def services(**changes: Any) -> Services:
    fields: dict[str, Any] = {
        "retriever": Retriever(),
        "selector": Selector(),
        "works": works,
        "find_references": names("rig/1/1/1"),
        "library": Library(),
        "mantra_texts": texts,
    }
    fields.update(changes)
    return Services(**fields)


async def ask(svc: Services, question: str = QUESTION, mode: str = "normal") -> list[Event]:
    return [
        e
        async for e in answer_question(question, request_id="t", services=svc, mode=mode)  # type: ignore[arg-type]
    ]


def kinds(events: Sequence[Event]) -> list[str]:
    return [
        e.kind if e.kind != "stage" or e.stage is None else f"{e.stage.stage}.{e.stage.status}"
        for e in events
    ]


async def test_a_named_mantra_s_answer_starts_with_its_line_before_search_and_sentences(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)  # nothing registered: no model call is made
    writes(monkeypatch)
    events = await ask(services())
    order = kinds(events)
    assert order.count("mantra") == 1
    assert order.index("mantra") < order.index("search.start") < order.index("sentence")
    (line,) = next(e for e in events if e.kind == "mantra").mantras
    assert line == MantraLine(
        mantra_id="rig/1/1/1", display="Rigveda 1.1.1", text=ROWS["rig/1/1/1"].text_accented
    )
    assert events[-1].decision is Decision.ANSWERED


async def test_passages_only_for_a_named_mantra_has_the_line_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    events = await ask(services(), mode="passages_only")
    order = kinds(events)
    assert order.index("mantra") < order.index("passages")


async def test_up_to_the_mantras_read_in_the_order_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    named = ("yajur/1/1", "rig/1/1/2", "rig/1/1/1", "sama/9")  # four named; three are read
    events = await ask(services(find_references=names(*named)), mode="passages_only")
    (event,) = [e for e in events if e.kind == "mantra"]
    assert [line.mantra_id for line in event.mantras] == list(named[:3])
    assert event.mantras[0].text == ROWS["yajur/1/1"].text  # plain for the Yajurveda


async def test_no_line_without_a_named_mantra_or_without_the_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    events = await ask(
        services(find_references=names()), "What does the invented lamp do?", "passages_only"
    )
    assert "mantra" not in kinds(events)
    events = await ask(services(mantra_texts=None), mode="passages_only")
    assert "mantra" not in kinds(events)


async def test_a_failing_reader_leaves_the_line_out_and_the_answer_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)

    def broken(ids: Sequence[str]) -> dict[str, Row]:
        raise ConnectionError("the invented database is down")

    events = await ask(services(mantra_texts=broken), mode="passages_only")
    assert "mantra" not in kinds(events)
    assert "passages" in kinds(events)


class Store:
    """An approved-answer store that holds one answer for one exact question."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer

    async def nearest(self, vector: Sequence[float], k: int) -> list[tuple[Any, float]]:
        return []

    async def exact(self, key: str, language: str) -> Any:
        return self.answer


def approved(**changes: Any) -> Any:
    from vedic.answer.approved import ApprovedAnswer
    from vedic.contracts.models import Reference

    docs = {d.passage_id: d for d in documents_for(POOL, document_titles(POOL, WORKS))}
    cite = Citation(passage_id="p1", cited_text=docs["p1"].blocks[0], start_block=0, end_block=1)
    fields: dict[str, Any] = {
        "approved_answer_id": "a1",
        "question": "What does the invented lamp do?",
        "language": "en",
        "sentences": (Sentence(text="It burns.", citations=[cite]),),
        "references": (Reference(mantra_id="rig/1/1/1", work_id="wa", display="Rigveda 1.1.1"),),
        "reference_numbers": {"p1": 1},
    }
    fields.update(changes)
    return ApprovedAnswer(**fields)


async def test_an_approved_answer_is_served_with_the_mantra_line_it_was_drawn_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # X and D on #285: the committee sees the line on review, so the served answer shows it too.
    temp_gateway(tmp_path, monkeypatch.setenv)
    line = MantraLine(
        mantra_id="rig/1/1/1", display="Rigveda 1.1.1", text=ROWS["rig/1/1/1"].text_accented
    )
    svc = services(find_references=names(), approved=Store(approved(mantras=(line,))))
    events = await ask(svc, "What does the invented lamp do?")
    shown = [e.kind for e in events if e.kind != "stage"]
    assert shown[0] == "mantra" and events[-1].decision is Decision.APPROVED
    assert next(e for e in events if e.kind == "mantra").mantras == (line,)

    svc = services(find_references=names(), approved=Store(approved()))
    events = await ask(svc, "What does the invented lamp do?")
    assert "mantra" not in kinds(events)  # an answer approved before M1 had no line


async def test_coverage_shows_the_one_mantra_it_answers_about(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)

    async def call(role: str, prompt: Any, user: str, schema: type[Any], **_: Any) -> Any:
        fields = {
            "route": "coverage",
            "user_language": "en",
            "standalone_question": "Who comments on Rigveda 1.1.1 and 1.1.2?",
            "devanagari": "",
            "english": "",
            "sanskrit_terms": [],
            "commentators": [],
            "word_asked": None,
            "clarify_question": None,
            "clarify_options": [],
        }
        return Structured(value=schema(**fields), reply=REPLY)

    monkeypatch.setattr(understand_step, "complete_structured", call)
    svc = services(find_references=names("rig/1/1/1", "rig/1/1/2"))
    events = await ask(svc, "Who comments on Rigveda 1.1.1 and 1.1.2?")
    (event,) = [e for e in events if e.kind == "mantra"]
    assert [line.mantra_id for line in event.mantras] == ["rig/1/1/1"]
    assert events[-1].decision is Decision.ANSWERED
