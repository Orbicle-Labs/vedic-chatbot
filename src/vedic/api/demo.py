"""Invented answer streams, for session X's page and for the API's tests.

Every passage, sentence, title and reference here is made up. No library text.

    uv run python -m vedic.api.demo     writes the two fixtures below

    tests/fixtures/stream_invented.jsonl        one full answer: stages, two cited sentences,
                                                references with their numbers, done
    tests/fixtures/stream_invented_other.jsonl  the other endings, each line with a `stream`
                                                name: clarify, not_found, error, partial,
                                                approved, deep, list, declined_related,
                                                passages, error_after_sentences, blocked,
                                                approved_partial

Each line is what the page receives for one server-sent event: {"event": ..., "data": ...}.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from vedic.answer.pipeline import AskRecord, Event
from vedic.answer.understand import Turn
from vedic.api.stream import client_event
from vedic.contracts.models import (
    Answer,
    Citation,
    Clarify,
    Decision,
    Reference,
    Sentence,
    SentenceChecks,
    StageEvent,
    Support,
)
from vedic.core.config import REPO_ROOT

REQUEST_ID = "req-invented-0001"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "stream_invented.jsonl"
FIXTURE_OTHER = REPO_ROOT / "tests" / "fixtures" / "stream_invented_other.jsonl"
QUESTION = "When is the invented lamp lit?"


def _stage(
    request_id: str, stage: str, status: str, ms: int | None = None, count: int | None = None
) -> Event:
    event = StageEvent(
        request_id=request_id,
        stage=stage,
        status=status,
        message_key=f"stage.{stage}",
        elapsed_ms=ms,
        count=count,
    )
    return Event(kind="stage", stage=event)


# The page's format for a reference, as session C's code builds it: "<mantra> · <title>, <author>".
TITLE = "Invented title, Invented author"
OTHER_TITLE = "Another invented title, Another invented author"


def _reference(
    mantra_id: str, label: str, work_id: str | None = None, title: str = TITLE
) -> Reference:
    display = f"{label} · {title}" if work_id else label
    return Reference(mantra_id=mantra_id, work_id=work_id, display=display)


def _sentence(text: str, passage_id: str, cited: str, start: int, end: int) -> Sentence:
    return Sentence(
        text=text,
        citations=[
            Citation(passage_id=passage_id, cited_text=cited, start_block=start, end_block=end)
        ],
        checks=SentenceChecks(id_ok=True, span_ok=True, support=Support.SUPPORTED),
    )


def invented_events(request_id: str = REQUEST_ID) -> list[Event]:
    """One full answer, as session C's pipeline yields it."""
    first = _sentence(
        "An invented commentator says the lamp is lit at dawn.",
        "p-invented-lamp",
        "The lamp is lit at dawn. ",
        0,
        1,
    )
    second = _sentence(
        "Another invented commentator adds that it burns until the river wakes.",
        "p-invented-river",
        "It burns until the river wakes.",
        1,
        2,
    )
    references = (
        _reference("rig/1/2/3", "Invented Veda 1.2.3", "InventedWorkEnglish"),
        _reference("rig/1/2/3", "Invented Veda 1.2.3", "AnotherInventedWorkHindi", OTHER_TITLE),
    )
    related = (_reference("atharva/4/5/6", "Invented Veda 4.5.6"),)
    answer = Answer(
        request_id=request_id,
        decision=Decision.ANSWERED,
        language="en",
        sentences=[first, second],
        references=list(references),
        related_mantra_ids=["atharva/4/5/6"],
    )
    return [
        _stage(request_id, "understand", "start"),
        _stage(request_id, "understand", "done", 420),
        _stage(request_id, "search", "start"),
        _stage(request_id, "search", "done", 610),
        _stage(request_id, "select", "start"),
        _stage(request_id, "select", "done", 900),
        _stage(request_id, "write", "start"),
        Event(kind="sentence", sentence=first, works=("InventedWorkEnglish",)),
        Event(kind="sentence", sentence=second, works=("AnotherInventedWorkHindi",)),
        _stage(request_id, "write", "done", 1300),
        Event(
            kind="references",
            references=references,
            related=related,
            reference_numbers={"p-invented-lamp": 1, "p-invented-river": 2},
        ),
        Event(
            kind="done",
            decision=Decision.ANSWERED,
            answer=answer,
            record=AskRecord(request_id=request_id, question=QUESTION),
        ),
    ]


def other_endings(request_id: str = REQUEST_ID) -> dict[str, list[Event]]:
    """The endings that are not a full answer."""
    record = AskRecord(request_id=request_id, question=QUESTION)
    clarify = Clarify(
        question="Which invented lamp do you mean?", options=["The first", "The second"]
    )
    not_found = "This invented reply stands in for the fixed not-found text."
    return {
        "clarify": [
            _stage(request_id, "understand", "start"),
            _stage(request_id, "understand", "done", 380),
            Event(kind="clarify", clarify=clarify),
            Event(
                kind="done",
                decision=Decision.CLARIFY,
                answer=Answer(
                    request_id=request_id,
                    decision=Decision.CLARIFY,
                    language="en",
                    clarify=clarify,
                ),
                record=record,
            ),
        ],
        "not_found": [
            _stage(request_id, "search", "start"),
            _stage(request_id, "search", "done", 640),
            Event(
                kind="done",
                decision=Decision.DECLINED,
                fixed_text=not_found,
                answer=Answer(request_id=request_id, decision=Decision.DECLINED, language="en"),
                record=record,
            ),
        ],
        "error": [
            _stage(request_id, "understand", "start"),
            Event(
                kind="error",
                fixed_text="This invented reply stands in for the fixed error text.",
                record=record,
            ),
        ],
        **_more_endings(request_id, record),
    }


def _done(
    request_id: str,
    record: AskRecord,
    decision: Decision,
    fixed_text: str | None = None,
    **answer: object,
) -> Event:
    return Event(
        kind="done",
        decision=decision,
        fixed_text=fixed_text,
        answer=Answer.model_validate(
            {"request_id": request_id, "decision": decision, "language": "en", **answer}
        ),
        record=record,
    )


def _more_endings(request_id: str, record: AskRecord) -> dict[str, list[Event]]:
    """The other shapes the page must show, each as session C's pipeline sends it (X1.2)."""
    from vedic.answer.lists import ShownList, ShownRow
    from vedic.answer.pipeline import Part, ShownPassage

    lamp = _sentence(
        "An invented commentator says the lamp is lit at dawn.",
        "p-invented-lamp",
        "The lamp is lit at dawn. ",
        0,
        1,
    )
    river = _sentence(
        "An invented commentator says the river wakes at noon.",
        "p-invented-river",
        "The river wakes at noon.",
        0,
        1,
    )
    lamp_ref = _reference("rig/1/2/3", "Invented Veda 1.2.3", "InventedWorkEnglish")
    river_ref = _reference("rig/1/2/4", "Invented Veda 1.2.4", "InventedWorkEnglish")
    related = (
        _reference("atharva/4/5/6", "Invented Veda 4.5.6"),
        _reference("rig/7/8/9", "Invented Veda 7.8.9"),
    )
    numbers = {"p-invented-lamp": 1, "p-invented-river": 2}
    rows = (
        ShownRow(name="Invented metre", count=2, references=(lamp_ref, river_ref)),
        ShownRow(name="Invented metre, a variant", count=37, references=(related[1],)),
    )
    shown = ShownPassage(
        passage_id="p-invented-lamp",
        mantra_id="rig/1/2/3",
        work_id="InventedWorkEnglish",
        text="The lamp is lit at dawn. It burns until the river wakes.",
        reference=lamp_ref,
    )
    partial_text = "This invented reply stands in for the fixed partial text."
    list_text = "This invented reply stands in for the text of a list: 39 mantras, 2 names."
    related_text = "This invented reply stands in for the not-found text with related mantras."
    passages_text = "This invented reply stands in for the text of passages_only mode."
    return {
        "partial": [
            _stage(request_id, "write", "start"),
            Event(kind="sentence", sentence=lamp, works=("InventedWorkEnglish",)),
            _stage(request_id, "write", "done", 1200),
            Event(kind="references", references=(lamp_ref,), reference_numbers=numbers),
            _done(
                request_id,
                record,
                Decision.PARTIAL,
                partial_text,
                sentences=[lamp],
                references=[lamp_ref],
            ),
        ],
        "approved": [
            _stage(request_id, "understand", "start"),
            _stage(request_id, "understand", "done", 400),
            Event(kind="sentence", sentence=lamp, works=("InventedWorkEnglish",)),
            Event(kind="references", references=(lamp_ref,), reference_numbers=numbers),
            _done(
                request_id,
                record,
                Decision.APPROVED,
                sentences=[lamp],
                references=[lamp_ref],
                approved_answer_id="approved-invented-1",
            ),
        ],
        "deep": [
            _stage(request_id, "plan", "start"),
            _stage(request_id, "plan", "done", 2100, count=2),
            _stage(request_id, "search", "start"),
            _stage(request_id, "search", "done", 1800, count=120),
            _stage(request_id, "read", "start"),
            _stage(request_id, "read", "done", 900, count=42),
            _stage(request_id, "write", "start"),
            _stage(request_id, "write", "done", 11000, count=6),
            _stage(request_id, "check", "start"),
            _stage(request_id, "check", "done", 12000, count=5),
            Event(kind="part", part=Part(number=1, question="When is the invented lamp lit?")),
            Event(kind="sentence", sentence=lamp, works=("InventedWorkEnglish",)),
            Event(kind="part", part=Part(number=2, question="When does the invented river wake?")),
            Event(kind="sentence", sentence=river, works=("InventedWorkEnglish",)),
            Event(
                kind="references",
                references=(lamp_ref, river_ref),
                related=related,
                reference_numbers=numbers,
            ),
            _done(
                request_id,
                record,
                Decision.ANSWERED,
                sentences=[lamp, river],
                references=[lamp_ref, river_ref],
                related_mantra_ids=[r.mantra_id for r in related],
            ),
        ],
        "list": [
            _stage(request_id, "understand", "start"),
            _stage(request_id, "understand", "done", 300),
            Event(kind="list", listed=ShownList(kind="metre", total=39, rows=rows, complete=False)),
            _done(request_id, record, Decision.ANSWERED, list_text),
        ],
        "declined_related": [
            _stage(request_id, "search", "start"),
            _stage(request_id, "search", "done", 640),
            Event(kind="references", references=(), related=related),
            _done(
                request_id,
                record,
                Decision.DECLINED,
                related_text,
                related_mantra_ids=[r.mantra_id for r in related],
            ),
        ],
        "passages": [
            _stage(request_id, "search", "start"),
            _stage(request_id, "search", "done", 700),
            Event(kind="passages", passages=(shown,)),
            Event(
                kind="references",
                references=(lamp_ref,),
                reference_numbers={"p-invented-lamp": 1},
            ),
            _done(request_id, record, Decision.ANSWERED, passages_text, references=[lamp_ref]),
        ],
        "error_after_sentences": [
            _stage(request_id, "write", "start"),
            Event(kind="sentence", sentence=lamp, works=("InventedWorkEnglish",)),
            Event(
                kind="error",
                fixed_text="This invented reply stands in for the fixed error text.",
                record=record,
            ),
        ],
        "blocked": [
            _done(
                request_id,
                record,
                Decision.BLOCKED,
                "This invented reply stands in for the fixed blocked text.",
            ),
        ],
        "approved_partial": approved_partial(request_id, record),
    }


# Audit 2.1: a two-part partial answer that the committee approved, served again whole. The
# pieces are shared with tests/unit/api/test_approved_path.py, which checks that the live path
# (review, approval, store, exact and usual match) sends exactly this stream.
APPROVED_CHECKS = SentenceChecks(id_ok=True, span_ok=True, support=Support.SUPPORTED)


def _approved_sentence(text: str, *passages: str) -> Sentence:
    return Sentence(
        text=text,
        citations=[
            Citation(passage_id=p, cited_text=f"Invented words of {p}.", start_block=0, end_block=1)
            for p in passages
        ],
        checks=APPROVED_CHECKS,
    )


APPROVED_ID = "aa-partial"
APPROVED_QUESTION = "What do the invented commentators say of the lamp and the river?"
APPROVED_REFERENCES = (
    Reference(mantra_id="rig/1/2/3", work_id="w-a", display="Invented Veda 1.2.3 · Work A"),
    Reference(mantra_id="rig/1/2/3", work_id="w-b", display="Invented Veda 1.2.3 · Work B"),
    Reference(mantra_id="rig/1/2/4", work_id="w-a", display="Invented Veda 1.2.4 · Work A"),
)
APPROVED_NUMBERS = {"p-lamp-a": 1, "p-lamp-b": 2, "p-river-a": 3}
APPROVED_RELATED = (Reference(mantra_id="rig/1/2/5", display="Invented Veda 1.2.5"),)
APPROVED_NOTICE = "This invented reply stands in for the fixed partial text."
# (part number, part heading) -> its sentences, each with the works it cites
APPROVED_PARTS: tuple[tuple[int, str, tuple[tuple[Sentence, tuple[str, ...]], ...]], ...] = (
    (
        1,
        "What is said of the invented lamp?",
        (
            (
                _approved_sentence("An invented commentator says the lamp is lit.", "p-lamp-a"),
                ("w-a",),
            ),
            (
                _approved_sentence("Another invented commentator reads it as care.", "p-lamp-b"),
                ("w-b",),
            ),
        ),
    ),
    (
        2,
        "What is said of the invented river?",
        (
            (
                _approved_sentence(
                    "The first invented commentator says the river runs east.",
                    "p-river-a",
                    "p-lamp-a",
                ),
                ("w-a",),
            ),
        ),
    ),
)


def approved_body_events() -> list[Event]:
    """The parts, sentences and references, as first streamed and as served again."""
    from vedic.answer.pipeline import Part

    events: list[Event] = []
    for number, heading, sentences in APPROVED_PARTS:
        events.append(Event(kind="part", part=Part(number=number, question=heading)))
        for sentence, works in sentences:
            events.append(Event(kind="sentence", sentence=sentence, works=works))
    events.append(
        Event(
            kind="references",
            references=APPROVED_REFERENCES,
            related=APPROVED_RELATED,
            reference_numbers=APPROVED_NUMBERS,
        )
    )
    return events


def approved_partial(request_id: str, record: AskRecord) -> list[Event]:
    """The approved partial answer as the pipeline serves it: the committee's mark, the
    decision it was approved with, and its partial notice."""
    sentences = [s for _, _, part in APPROVED_PARTS for s, _ in part]
    done = _done(
        request_id,
        record,
        Decision.APPROVED,
        APPROVED_NOTICE,
        sentences=sentences,
        references=list(APPROVED_REFERENCES),
        related_mantra_ids=[r.mantra_id for r in APPROVED_RELATED],
        approved_answer_id=APPROVED_ID,
    )
    return [
        *approved_body_events(),
        done.model_copy(update={"original_decision": Decision.PARTIAL}),
    ]


async def invented_pipeline(
    question: str,
    request_id: str,
    earlier: Sequence[Turn] = (),
    mode: str = "normal",
    may_pay: bool = True,
    detailed: bool = False,
) -> AsyncIterator[Event]:
    """A stand-in for session C's pipeline, with the same events and invented text."""
    for event in invented_events(request_id):
        yield event


def write_fixtures(main: Path = FIXTURE, other: Path = FIXTURE_OTHER) -> tuple[int, int]:
    lines = [client_event(e, REQUEST_ID).model_dump_json() for e in invented_events()]
    main.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")  # in Git: "\n"
    rest: list[str] = []
    for name, events in other_endings().items():
        for event in events:
            dumped = client_event(event, REQUEST_ID).model_dump(mode="json")
            rest.append(json.dumps({"stream": name, **dumped}, ensure_ascii=False))
    other.write_text("\n".join(rest) + "\n", encoding="utf-8", newline="\n")
    return len(lines), len(rest)


if __name__ == "__main__":
    print("wrote {} and {} events".format(*write_fixtures()))
