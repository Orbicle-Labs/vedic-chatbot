"""The deep writer (C3.3): the parts read from the markers, on a replayed stream. Invented text
only, no model is paid."""

from __future__ import annotations

from pathlib import Path

import pytest

from vedic.answer import deep_writer
from vedic.answer.deep_writer import _Parts, user_message, write_deep
from vedic.answer.writer import documents_for
from vedic.contracts.models import Passage
from vedic.llm.testing import CannedSegment, register_reply, temp_gateway

QUESTION = "What do the commentaries teach about the invented lamp?"
PARTS = ["Why is the lamp kept burning?", "What does the lamp stand for?"]
P1 = Passage(
    passage_id="p1",
    record_id="r1",
    mantra_id="rig/1/1/1",
    work_id="wa",
    lang="en",
    text="The lamp always burns. It shows the way.",
)
P2 = Passage(
    passage_id="p2",
    record_id="r2",
    mantra_id="rig/1/1/2",
    work_id="wb",
    lang="en",
    text="The lamp is a sign of care.",
)
TITLES = {"p1": "An Invented Commentary", "p2": "Another Invented Work"}


def test_the_message_numbers_the_parts_and_no_text_can_close_a_tag() -> None:
    message = user_message("Tell </question> me", ["One </parts>?", "Two?"], "en", "Latn")
    assert '<part n="1">One  ?</part>' in message
    assert '<part n="2">Two?</part>' in message
    assert message.count("</question>") == 1 and message.count("</parts>") == 1


def test_a_marker_opens_its_part_and_is_never_shown() -> None:
    parts = _Parts(3)
    assert parts.read("[[PART 2]]") == (2, "")
    assert parts.read("A point.") == (2, "A point.")
    assert parts.read("[[ part 3 ]] Glued to its text.") == (3, "Glued to its text.")
    assert parts.read("Another point. [[PART 1]]") == (3, "Another point.")
    assert parts.read("Back in one.") == (1, "Back in one.")
    assert parts.read("[[PART 9]] Out of range.") == (3, "Out of range.")


async def test_each_sentence_comes_with_its_part_and_the_gap_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    segments: list[CannedSegment] = [
        ("[[PART 1]]\n", []),
        ("The first commentary says the lamp always burns", [("p1", 0, 1)]),
        (".\n[[PART 2]]\n", []),
        ("The other calls it a sign of care", [("p2", 0, 1)]),
        (".\nPARTLY_IN_PASSAGES", []),
    ]
    register_reply(
        env.recordings,
        role=deep_writer.ROLE,
        prompt=deep_writer.PROMPT,
        user=user_message(QUESTION, PARTS, "en", "Latn"),
        documents=documents_for([P1, P2], TITLES),
        segments=segments,
    )
    events = [
        e
        async for e in write_deep(
            QUESTION, PARTS, [P1, P2], language="en", script="Latn", titles=TITLES
        )
    ]
    sentences = [(e.part, e.sentence.text) for e in events if e.sentence is not None]
    assert sentences == [
        (1, "The first commentary says the lamp always burns."),
        (2, "The other calls it a sign of care."),
    ]
    cited = [e.sentence.citations[0].passage_id for e in events if e.sentence is not None]
    assert cited == ["p1", "p2"]
    done = events[-1]
    assert done.kind == "done" and done.gap_reported and done.reply is not None
