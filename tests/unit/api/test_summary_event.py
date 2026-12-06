"""D-78: the summary on top of an answer, as the API carries it. Session C's step writes it; the
API sends it to the page, keeps it in the shown answer for the review, and a measured run
turns it off. Invented text only; no model and no database."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vedic.api import demo, wiring
from vedic.api.app import app
from vedic.api.shown import ShownAnswer
from vedic.api.stream import SUMMARY_PLANNED, ClientEvent, client_event
from vedic.guard.limits import Limits, RateLimiter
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


# ---------------------------------------------------------------- summary_planned on the stream


@pytest.fixture
def ask(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., list[Any]]]:
    """POST /v1/ask on the invented pipeline, with the summary switch and the mode as a test
    sets them; the app's state is put back afterwards."""
    monkeypatch.setenv("VEDIC_ASK_LOG", str(tmp_path / "ask_log.jsonl"))
    names = ("pipeline", "audit", "limits", "mode", "summary_on")
    saved = {name: getattr(app.state, name) for name in names}
    app.state.pipeline = demo.invented_pipeline
    app.state.audit = lambda request_id, session_id, earlier, record, shown=None: None
    app.state.limits = RateLimiter(Limits(1000, 1000, 1000))

    def asked(summary_on: bool, mode: Callable[[], str] = lambda: "normal") -> list[Any]:
        app.state.summary_on, app.state.mode = summary_on, mode
        response = TestClient(app).post("/v1/ask", json={"question": demo.QUESTION})
        assert response.status_code == 200
        found = []
        for block in response.text.strip().split("\n\n"):
            lines = block.splitlines()
            kind = next(line[7:] for line in lines if line.startswith("event: "))
            data = next(line[6:] for line in lines if line.startswith("data: "))
            found.append((kind, json.loads(data)))
        return found

    yield asked
    for name, value in saved.items():
        setattr(app.state, name, value)


def planned_on(events: list[Any]) -> list[int]:
    return [i for i, (_, data) in enumerate(events) if SUMMARY_PLANNED in data]


def test_the_first_stage_says_a_summary_may_come_when_the_switch_is_on(
    ask: Callable[..., list[Any]],
) -> None:
    events = ask(summary_on=True)
    first = next(i for i, (kind, _) in enumerate(events) if kind == "stage")
    assert planned_on(events) == [first]  # once, on the first stage, on no other event
    assert events[first][1][SUMMARY_PLANNED] is True


def test_no_event_says_so_when_the_switch_is_off(ask: Callable[..., list[Any]]) -> None:
    assert planned_on(ask(summary_on=False)) == []


def test_no_event_says_so_when_the_question_cannot_get_a_summary(
    ask: Callable[..., list[Any]],
) -> None:
    from vedic.guard.modes import ModeReader

    capped = ModeReader(stored=lambda: "normal", spent=lambda: 50.0, cap=lambda: 40.0)
    assert planned_on(ask(summary_on=True, mode=capped)) == []  # past the cap
    assert planned_on(ask(summary_on=True, mode=lambda: "passages_only")) == []


@pytest.mark.parametrize(("built", "on"), [(SummaryOn(), True), (NoSummaryField(), False)])
def test_the_api_reads_the_summary_switch_from_the_services_it_wired(
    monkeypatch: pytest.MonkeyPatch, built: object, on: bool
) -> None:
    async def live(scope: str, on_services: Any = None, **_: Any) -> Any:
        on_services(built)
        return demo.invented_pipeline

    names = ("pipeline", "wired", "summary_on")
    saved = {name: getattr(app.state, name) for name in names}
    monkeypatch.setattr(wiring, "live_pipeline", live)
    monkeypatch.setenv(wiring.SCOPE_ENV, "mini")
    app.state.pipeline, app.state.summary_on = None, not on
    try:
        with TestClient(app):
            assert app.state.summary_on is on
    finally:
        for name, value in saved.items():
            setattr(app.state, name, value)
