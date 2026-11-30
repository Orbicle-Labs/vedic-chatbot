"""The shown answer the API keeps for the review (D2.5). Invented text only."""

from __future__ import annotations

from vedic.api.shown import ShownAnswer
from vedic.api.stream import ClientEvent


def event(kind: str, **data: object) -> ClientEvent:
    return ClientEvent.model_validate({"event": kind, "data": data})


def test_sentences_carry_the_part_they_came_under_and_done_its_decision() -> None:
    shown = ShownAnswer()
    sentence = {"text": "An invented sentence.", "citations": []}
    for e in (
        event("stage", stage="search", status="done"),
        event("sentence", sentence=sentence, works=["w1"]),
        event("part", number=1, question="An invented part?"),
        event("sentence", sentence=sentence, works=["w2"]),
        event("part", number=2, question="Another invented part?"),
        event("sentence", sentence=sentence, works=[]),
        event(
            "references",
            references=[{"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented 1.1.1"}],
            related=[],
            reference_numbers={"p1": 1},
        ),
        event(
            "done",
            request_id="r1",
            decision="answered",
            language="en",
            approved_answer_id=None,
            fixed_text=None,
        ),
    ):
        shown.add(e)
    body = shown.body()
    assert [s["part"] for s in body["sentences"]] == [None, 1, 2]
    assert [s["works"] for s in body["sentences"]] == [["w1"], ["w2"], []]
    assert len(body["parts"]) == 2 and body["reference_numbers"] == {"p1": 1}
    assert body["decision"] == "answered" and body["language"] == "en"
    assert "request_id" not in body
