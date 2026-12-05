"""Rule 6 read strictly (C's line of 5 Dec 23:55 IST, 94540af): quotation marks around Devanagari
in a written sentence's own words stay only when a cited passage, a cited mantra or the question
holds the words word for word. Otherwise the marks come off, and nothing else changes. The
service has it on since D-77; `Services`' own default is off. Invented text only."""

from __future__ import annotations

import threading
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from vedic.answer import pipeline
from vedic.answer.pipeline import Event, Services, answer_question
from vedic.answer.quote_marks import Unquoted, marked, unquote, unquote_sentence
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
    SentenceChecks,
    Support,
    Understanding,
)
from vedic.llm.gateway import Reply, Usage
from vedic.llm.testing import temp_gateway

# Invented words: a lamp's invented name in the passage, an invented word found nowhere, and
# invented syllables as a mantra's text and pada.
PASSAGE = "An invented commentary names the lamp कल्पित दीपक here. It burns at dawn."
NOWHERE = "झलमल"
MANTRA_TEXT = "कखगो॑ घङचो॑ ।"
MANTRA_PADA = "कखगो । घङचो ।"


# The rule.


def test_a_segment_found_in_a_cited_passage_keeps_its_marks() -> None:
    text = 'The lamp is called "कल्पित दीपक" there.'
    assert unquote(text, [PASSAGE]) == Unquoted(text=text, removed=0)


def test_a_segment_found_nowhere_loses_its_marks_and_nothing_else_changes() -> None:
    text = f'The lamp is also called "{NOWHERE}" there.'
    assert unquote(text, [PASSAGE]) == Unquoted(
        text=f"The lamp is also called {NOWHERE} there.", removed=1
    )


def test_every_kind_of_mark_is_read() -> None:
    for opening, closing in (("'", "'"), ('"', '"'), ("‘", "’"), ("“", "”")):
        text = f"It is called {opening}{NOWHERE}{closing}, and {opening}दीपक{closing} too."
        assert (
            unquote(text, [PASSAGE]).text
            == f"It is called {NOWHERE}, and {opening}दीपक{closing} too."
        )


def test_only_whole_words_count_as_found() -> None:
    assert unquote('The word "दीप" is part of a longer one.', [PASSAGE]).removed == 1
    assert unquote('The words "कल्पित दीपक" stand whole.', [PASSAGE]).removed == 0


def test_accent_marks_danda_and_spacing_do_not_count() -> None:
    for quoted in ("कखगो घङचो", "कखगो॑ घङचो॑", "कखगो।  घङचो"):
        assert unquote(f'The mantra says "{quoted}" here.', [MANTRA_TEXT]).removed == 0


def test_a_segment_with_an_ellipsis_needs_each_piece_found() -> None:
    assert unquote('It says "कल्पित ... here"', [PASSAGE]).removed == 0  # Latin inside: not judged
    assert unquote('It says "कल्पित … दीपक"', [PASSAGE]).removed == 0
    assert unquote(f'It says "कल्पित … {NOWHERE}"', [PASSAGE]).removed == 1


def test_roman_and_mixed_segments_are_left_as_written() -> None:
    for text in ("The word 'soma' is not in the passage.", f'It is "{NOWHERE} (the glitter)".'):
        assert unquote(text, [PASSAGE]) == Unquoted(text=text, removed=0)


def test_an_apostrophe_opens_and_closes_nothing() -> None:
    text = f"The god's lamp is called '{NOWHERE}', the gods' own."
    assert unquote(text, [PASSAGE]).text == f"The god's lamp is called {NOWHERE}, the gods' own."


def test_a_stray_straight_quote_beside_devanagari_pairs_with_nothing() -> None:
    """D's note on #392: a stray mark right after a Devanagari word would pair with the next
    real opening mark and take it off, leaving the real closing mark alone."""
    for text in (f"दीपक' and '{NOWHERE}' here.", f"'दीपक and '{NOWHERE}' here."):
        assert unquote(text, [PASSAGE]).text == text.replace(f"'{NOWHERE}'", NOWHERE)
    text = f"दीपक' {NOWHERE} 'दीपक' here."  # D's case: the found quote keeps both its marks
    assert unquote(text, [PASSAGE]) == Unquoted(text=text, removed=0)


def test_marks_of_one_kind_inside_another_are_read_as_spaces() -> None:
    assert unquote("It is “कल्पित ‘दीपक’” there.", [PASSAGE]).removed == 0
    assert marked("It is “कल्पित ‘दीपक’” there.") == ["दीपक", "कल्पित ‘दीपक’"]


def test_the_question_is_a_source() -> None:
    text = f'You asked about "{NOWHERE}".'
    assert unquote(text, [PASSAGE, f"What is {NOWHERE}?"]).removed == 0


def test_a_second_pass_changes_nothing() -> None:
    text = f'"{NOWHERE}" and "दीपक" and "कल्पित {NOWHERE}" and "दीप".'
    once = unquote(text, [PASSAGE])
    assert once.removed == 3
    assert unquote(once.text, [PASSAGE]) == Unquoted(text=once.text, removed=0)


def test_a_sentence_keeps_its_citations_and_checks() -> None:
    cite = Citation(passage_id="p1", cited_text="It burns at dawn.", start_block=1, end_block=2)
    checks = SentenceChecks(id_ok=True, span_ok=True, support=Support.SUPPORTED)
    sentence = Sentence(text=f'It is "{NOWHERE}".', citations=[cite], checks=checks)
    done = unquote_sentence(sentence, [PASSAGE])
    assert done == Sentence(text=f"It is {NOWHERE}.", citations=[cite], checks=checks)
    kept = Sentence(text='It is "दीपक".', citations=[cite], checks=checks)
    assert unquote_sentence(kept, [PASSAGE]) is kept


# The stream.


@dataclass(frozen=True)
class Row:
    veda: str
    text: str
    text_accented: str
    pada: str
    pada_accented: str


ROWS = {"rig/1/1/1": Row("rig", MANTRA_TEXT, MANTRA_TEXT, MANTRA_PADA, MANTRA_PADA)}
POOL = [
    Passage(
        passage_id="p1",
        record_id="r1",
        mantra_id="rig/1/1/1",
        work_id="wa",
        lang="en",
        text=PASSAGE,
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
QUESTION = "Rigveda 1.1.1"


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


def find(text: str) -> References:
    found = "Rigveda" in text
    span = ((text.index("Rigveda"), len(text)),) if found else ()
    return References(mantra_ids=("rig/1/1/1",) if found else (), spans=span)


class Reader:
    """The mantra reader, counting its calls; `broken` raises as a failed read would."""

    def __init__(self, *, broken: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.broken = broken

    def __call__(self, ids: Sequence[str]) -> dict[str, Row]:
        self.calls.append(list(ids))
        if self.broken:
            raise ConnectionError
        return {i: ROWS[i] for i in ids if i in ROWS}


def writes(monkeypatch: pytest.MonkeyPatch, *texts: str) -> Citation:
    docs = {d.passage_id: d for d in documents_for(POOL, document_titles(POOL, WORKS))}
    cite = Citation(passage_id="p1", cited_text=docs["p1"].blocks[0], start_block=0, end_block=1)

    async def write(*args: Any, **kwargs: Any) -> AsyncIterator[WriterEvent]:
        for text in texts:
            yield WriterEvent(kind="sentence", sentence=Sentence(text=text, citations=[cite]))
        yield WriterEvent(kind="done", reply=REPLY)

    async def check(sentence: Sentence, titles: Any, **_: Any) -> Supported:
        checks = sentence.checks.model_copy(update={"support": Support.SUPPORTED})
        return Supported(sentence=sentence.model_copy(update={"checks": checks}), reply=REPLY)

    monkeypatch.setattr(pipeline, "write", write)
    monkeypatch.setattr(pipeline, "check_support", check)
    return cite


def services(**changes: Any) -> Services:
    fields: dict[str, Any] = {
        "retriever": Retriever(),
        "selector": Selector(),
        "works": works,
        "find_references": find,
        "library": Library(),
        "mantra_texts": Reader(),
    }
    fields.update(changes)
    return Services(**fields)


async def ask(svc: Services) -> list[Event]:
    return [e async for e in answer_question(QUESTION, request_id="t", services=svc)]


def shown(events: Sequence[Event]) -> tuple[list[str], list[str]]:
    """The sentences as the page got them, and as the `done` answer holds them."""
    streamed = [e.sentence.text for e in events if e.kind == "sentence" and e.sentence]
    done = events[-1].answer
    assert done is not None
    return streamed, [s.text for s in done.sentences]


WRITTEN = (
    f'The lamp is called "{NOWHERE}" by none.',
    'The lamp is called "कल्पित दीपक" here.',
    'Its mantra says "कखगो घङचो" at dawn.',
)
UNQUOTED = (
    f"The lamp is called {NOWHERE} by none.",
    'The lamp is called "कल्पित दीपक" here.',
    'Its mantra says "कखगो घङचो" at dawn.',
)


async def test_the_switch_is_off_by_default_and_then_nothing_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    writes(monkeypatch, *WRITTEN)
    reader = Reader()
    assert (
        Services(retriever=Retriever(), selector=Selector(), works=works).unquote_unfound is False
    )
    events = await ask(services(mantra_texts=reader))
    assert shown(events) == (list(WRITTEN), list(WRITTEN))
    assert reader.calls == [["rig/1/1/1"]]  # the mantra line's read only


async def test_on_the_page_and_the_done_answer_lose_the_same_marks_and_keep_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    cite = writes(monkeypatch, *WRITTEN)
    reader = Reader()
    events = await ask(services(mantra_texts=reader, unquote_unfound=True))
    assert shown(events) == (list(UNQUOTED), list(UNQUOTED))
    done = events[-1]
    assert done.decision is Decision.ANSWERED and done.answer is not None
    assert all(s.citations == [cite] for s in done.answer.sentences)
    assert [r.mantra_id for r in done.answer.references] == ["rig/1/1/1"]
    # The line's read, then one read for the first sentence; the third finds its mantra cached.
    assert reader.calls == [["rig/1/1/1"], ["rig/1/1/1"]]


async def test_a_failed_mantra_read_only_leaves_the_mantras_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    temp_gateway(tmp_path, monkeypatch.setenv)
    writes(monkeypatch, *WRITTEN)
    events = await ask(services(mantra_texts=Reader(broken=True), unquote_unfound=True))
    assert events[-1].decision is Decision.ANSWERED
    streamed, done = shown(events)
    assert streamed == done == [UNQUOTED[0], UNQUOTED[1], "Its mantra says कखगो घङचो at dawn."]


async def test_an_approved_answer_is_shown_as_people_approved_it() -> None:
    run = pipeline._Run(request_id="t", question=QUESTION, approved_by="exact")
    unquoting = pipeline._Unquoting(run, Reader())
    event = Event(kind="sentence", sentence=Sentence(text=WRITTEN[0]))
    assert await unquoting.event(event) is event


async def test_a_mantra_read_past_the_deadline_counts_as_failed() -> None:
    """D's note on #392: the step runs after the deadline's guard, so a read that hangs gets
    only what is left of the request's time, and then counts as failed."""
    release = threading.Event()

    def hung(ids: Sequence[str]) -> dict[str, Row]:
        release.wait(5)
        return {i: ROWS[i] for i in ids if i in ROWS}

    run = pipeline._Run(request_id="t", question=QUESTION)
    run.by_id = {"p1": POOL[0]}
    run.began -= 10  # ten seconds into a request with a one-second deadline
    unquoting = pipeline._Unquoting(run, hung, deadline_s=1.0)
    cite = Citation(passage_id="p1", cited_text="It burns at dawn.", start_block=1, end_block=2)
    started = time.perf_counter()
    try:
        shown = await unquoting.sentence(Sentence(text=WRITTEN[2], citations=[cite]))
    finally:
        release.set()
    assert time.perf_counter() - started < 1
    assert shown.text == "Its mantra says कखगो घङचो at dawn."
