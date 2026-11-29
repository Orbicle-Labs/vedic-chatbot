"""Invented answer streams, for session X's page and for the API's tests.

Every passage, sentence, title and reference here is made up. No library text.

    uv run python -m vedic.api.demo     writes the two fixtures below

    tests/fixtures/stream_invented.jsonl        one full answer: stages, two cited sentences,
                                                references with their numbers, done
    tests/fixtures/stream_invented_other.jsonl  the other endings, each line with a `stream`
                                                name: clarify, not_found and error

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


def _stage(request_id: str, stage: str, status: str, ms: int | None = None) -> Event:
    event = StageEvent(
        request_id=request_id,
        stage=stage,
        status=status,
        message_key=f"stage.{stage}",
        elapsed_ms=ms,
    )
    return Event(kind="stage", stage=event)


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
        Reference(
            mantra_id="rig/1/2/3", work_id="InventedWorkEnglish", display="Invented Veda 1.2.3"
        ),
        Reference(
            mantra_id="rig/1/2/3", work_id="AnotherInventedWorkHindi", display="Invented Veda 1.2.3"
        ),
    )
    related = (Reference(mantra_id="atharva/4/5/6", display="Invented Veda 4.5.6"),)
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
    }


async def invented_pipeline(
    question: str, request_id: str, earlier: Sequence[Turn] = (), mode: str = "normal"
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
