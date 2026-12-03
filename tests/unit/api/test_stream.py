"""What `vedic.api.stream` lets through to the page, event by event. Invented values only."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from vedic.answer.lists import ShownList, ShownRow
from vedic.api.stream import client_event, sse
from vedic.contracts.models import Reference


def test_a_list_answer_reaches_the_page_with_its_rows_counts_and_references() -> None:
    listed = ShownList(
        kind="metre",
        total=3,
        rows=(
            ShownRow(
                name="invented main metre",
                count=2,
                references=(
                    Reference(mantra_id="rig/1/1/1", display="Rigveda 1.1.1"),
                    Reference(mantra_id="sama/2", display="Samaveda 2"),
                ),
            ),
            ShownRow(
                name="invented variant",
                count=1,
                references=(Reference(mantra_id="yajur/1/1", display="Yajurveda 1.1"),),
            ),
        ),
        complete=False,
    )
    event = client_event(SimpleNamespace(kind="list", listed=listed), "req-1")
    assert event.event == "list"
    assert event.data["kind"] == "metre" and event.data["total"] == 3
    assert event.data["complete"] is False
    assert [row["count"] for row in event.data["rows"]] == [2, 1]
    assert event.data["rows"][0]["references"][1]["mantra_id"] == "sama/2"
    assert sse(event).startswith("event: list\ndata: {")


def test_a_deep_answer_s_part_reaches_the_page_with_its_number_and_question() -> None:
    from vedic.answer.pipeline import Part

    part = Part(number=2, question="An invented sub-question?")
    event = client_event(SimpleNamespace(kind="part", part=part), "req-1")
    assert event.event == "part"
    assert event.data == {"number": 2, "question": "An invented sub-question?"}


def test_passages_reach_the_page_whole_with_their_references() -> None:
    from vedic.answer.pipeline import ShownPassage

    shown = ShownPassage(
        passage_id="p1",
        mantra_id="rig/1/1/1",
        work_id="InventedWork",
        text="An invented passage, shown whole.",
        reference=Reference(mantra_id="rig/1/1/1", work_id="InventedWork", display="Rigveda 1.1.1"),
    )
    event = client_event(SimpleNamespace(kind="passages", passages=(shown,)), "req-1")
    assert event.event == "passages"
    [passage] = event.data["passages"]
    assert passage["text"] == "An invented passage, shown whole."
    assert passage["reference"]["display"] == "Rigveda 1.1.1"


def test_the_mantra_line_reaches_the_page_and_the_fold_keeps_it() -> None:
    # M1 (#137): C's pipeline sends the named mantras once, before anything else is shown.
    # An unknown kind would have turned the whole answer into the safe error.
    from vedic.answer.mantra_line import MantraLine
    from vedic.api.shown import ShownAnswer

    line = MantraLine(
        mantra_id="rig/1/1/1", display="Invented Veda 1.1.1", text="An invented line."
    )
    event = client_event(SimpleNamespace(kind="mantra", mantras=(line,)), "req-1")
    assert event.event == "mantra"
    assert event.data == {
        "mantras": [
            {
                "mantra_id": "rig/1/1/1",
                "display": "Invented Veda 1.1.1",
                "text": "An invented line.",
            }
        ]
    }
    assert sse(event).startswith("event: mantra\n")
    drawn = ShownAnswer()
    drawn.add(event)
    assert drawn.body()["mantras"] == event.data["mantras"]  # kept as shown, for the review


def test_an_unknown_event_kind_never_reaches_the_page() -> None:
    with pytest.raises(ValueError, match="unknown pipeline event kind"):
        client_event(SimpleNamespace(kind="audit"), "req-1")


def test_the_recorded_endings_hold_every_shape_the_page_shows() -> None:
    import json

    from vedic.api import demo

    lines = demo.FIXTURE_OTHER.read_text(encoding="utf-8").splitlines()
    streams = {json.loads(line)["stream"] for line in lines}
    assert streams == {
        "clarify",
        "not_found",
        "error",
        "partial",
        "approved",
        "deep",
        "list",
        "declined_related",
        "passages",
        "error_after_sentences",
        "blocked",
        "approved_partial",  # audit 2.1: an approved partial deep answer, served whole
    }
    kinds = {json.loads(line)["event"] for line in lines}
    assert {"part", "passages", "list", "references", "sentence", "error", "done"} <= kinds
