"""D-78: the summary on top of an answer, as the API carries it. Session C's step writes it; the
API sends it to the page, keeps it in the shown answer for the review, and a measured run
turns it off. Invented text only; no model and no database."""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Sequence
from types import SimpleNamespace
from typing import Any

import pytest

from vedic.api import wiring
from vedic.api.shown import ShownAnswer
from vedic.api.stream import ClientEvent, client_event
from vedic.ops import approved


def summary_event() -> SimpleNamespace:
    """A summary event as session C's pipeline sends it: sentences with their statements."""
    lines = (
        SimpleNamespace(text="An invented summary of the first two points.", rests_on=(1, 2)),
        SimpleNamespace(text="An invented summary of the third point.", rests_on=(3,)),
    )
    return SimpleNamespace(kind="summary", summary=lines)


def test_the_summary_reaches_the_page_with_the_statements_each_sentence_rests_on() -> None:
    out = client_event(summary_event(), "r1")
    assert out.event == "summary"
    assert out.data == {
        "request_id": "r1",
        "sentences": [
            {"text": "An invented summary of the first two points.", "rests_on": [1, 2]},
            {"text": "An invented summary of the third point.", "rests_on": [3]},
        ],
    }
    assert "language" not in out.data  # the done event carries it


def test_the_shown_answer_keeps_the_summary_for_the_review_and_none_when_none_came() -> None:
    shown = ShownAnswer()
    for event in (
        ClientEvent(event="sentence", data={"sentence": {"text": "An invented point."}}),
        client_event(summary_event(), "r1"),
        ClientEvent(event="done", data={"request_id": "r1", "decision": "answered"}),
    ):
        shown.add(event)
    body = shown.body()
    assert [line["rests_on"] for line in body["summary"]] == [[1, 2], [3]]
    assert body["decision"] == "answered"
    assert ShownAnswer().body()["summary"] == []


CITED = {
    "text": "An invented lamp is lit at dawn.",
    "citations": [{"passage_id": "p1", "cited_text": "lamp", "start_block": 0, "end_block": 1}],
}
SHOWN: dict[str, Any] = {
    "sentences": [{"sentence": CITED, "works": ["w1"], "part": None}],
    "parts": [],
    "references": [{"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented 1.1.1"}],
    "related": [],
    "reference_numbers": {"p1": 1},
    "decision": "answered",
    "language": "en",
    "fixed_text": None,
    "summary": [{"text": "An invented summary.", "rests_on": [1]}],
}


def test_the_review_shows_the_summary_the_visitor_saw() -> None:
    detail = approved._detail({"id": "r1"}, SHOWN, [], [], lambda ids: {})
    assert detail["summary"] == [{"text": "An invented summary.", "rests_on": [1]}]
    assert (
        approved._detail({"id": "r1"}, {"sentences": []}, [], [], lambda ids: {})["summary"] == []
    )


def test_an_approved_answer_keeps_its_statements_and_never_the_summary() -> None:
    asked = {
        "request_id": "req-invented",
        "question": "When is the invented lamp lit?",
        "language": "en",
        "decision": "answered",
        "earlier": [],
        "record": {},
        "shown": SHOWN,
    }
    values = approved.approved_values(asked, embed_question=lambda q: [1.0])
    assert "summary" not in values["answer"]  # D-78: an approved answer has no summary
    assert values["answer"]["sentences"] == SHOWN["sentences"]
    assert "summary" in SHOWN  # the reported answer itself is left as it was


@dataclasses.dataclass(frozen=True)
class SummaryOn:
    """Services as session C's build_services makes them with the summary on."""

    summary: object | None = "the summary's settings"


@dataclasses.dataclass(frozen=True)
class NoSummaryField:
    """Services from before session C's summary field."""

    support_check: bool = True


@pytest.mark.parametrize(
    ("built", "asked", "seen"),
    [
        (SummaryOn(), {"summary": False}, None),  # a measured run: off
        (SummaryOn(), {}, "the summary's settings"),  # the API: as C built it
        (SummaryOn(summary=None), {"summary": True}, None),  # True never turns it on
    ],
)
async def test_the_wiring_only_ever_turns_the_summary_off(
    monkeypatch: pytest.MonkeyPatch, built: SummaryOn, asked: dict[str, bool], seen: object
) -> None:
    async def build(scope: str) -> SummaryOn:
        return built

    wired: list[Any] = []
    monkeypatch.setattr(wiring, "build_services", build)
    await wiring.live_pipeline("mini", on_services=wired.append, **asked)
    assert [services.summary for services in wired] == [seen]


async def test_the_wiring_turns_off_nothing_on_services_with_no_summary_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def build(scope: str) -> NoSummaryField:
        return NoSummaryField()

    async def answer(
        question: str, *, request_id: str, services: Any, earlier: Sequence[Any], **_: Any
    ) -> AsyncIterator[str]:
        yield "done"

    monkeypatch.setattr(wiring, "build_services", build)
    monkeypatch.setattr(wiring, "answer_question", answer)
    pipeline = await wiring.live_pipeline("mini", summary=False)
    assert [e async for e in pipeline("q?", "r1", ())] == ["done"]
