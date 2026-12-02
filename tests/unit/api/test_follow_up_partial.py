"""Audit item 2.3: a follow-up to a partial answer still has the answer it follows.

The API keeps each turn for the next question (vedic.api.sessions). A partial answer once kept
only its partial notice, so a question about its second point reached the understand step with
nothing of the points themselves. Now the turn holds the answer as the visitor saw it: the
partial notice, each part's heading and its sentences, and the references code built.
Invented text only."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vedic.answer.pipeline import AskRecord, Event
from vedic.answer.understand import MAX_ANSWER_CHARS, Turn, user_message
from vedic.api import demo
from vedic.api.app import app
from vedic.contracts.models import Decision
from vedic.guard.limits import Limits, RateLimiter
from vedic.ops import asklog

FIRST = "What do the invented commentators say of the lamp and the river?"
FOLLOW_UP = "And what more about the second point?"
NOTICE = demo.APPROVED_NOTICE
SECOND_POINT = "The first invented commentator says the river runs east."
ANSWERS: dict[str, list[Event]] = {}  # a question -> the events it gets; else partial_answer()


def partial_answer() -> list[Event]:
    """A two-part partial answer as the pipeline streams it (vedic.api.demo's invented one)."""
    return [
        *demo.approved_body_events(),
        Event(kind="done", decision=Decision.PARTIAL, fixed_text=NOTICE),
    ]


@pytest.fixture
def seen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[Turn, ...]]]:
    monkeypatch.setenv("VEDIC_ASK_LOG", str(tmp_path / "ask_log.jsonl"))
    earlier_turns: list[tuple[Turn, ...]] = []
    ANSWERS.clear()

    async def pipeline(
        question: str, request_id: str, earlier: Sequence[Turn] = (), **_: Any
    ) -> AsyncIterator[Event]:
        earlier_turns.append(tuple(earlier))
        for event in ANSWERS.get(question, partial_answer()):
            yield event

    saved = (app.state.pipeline, app.state.audit, app.state.limits, app.state.mode)
    app.state.pipeline = pipeline
    app.state.audit = lambda request_id, session_id, earlier, record, shown=None: asklog.append(
        request_id, session_id, record, earlier=earlier
    )
    app.state.limits = RateLimiter(Limits(1000, 1000, 1000))
    app.state.mode = lambda: "normal"
    yield earlier_turns
    app.state.pipeline, app.state.audit, app.state.limits, app.state.mode = saved
    ANSWERS.clear()


def ask(question: str, session_id: str) -> None:
    response = TestClient(app).post(
        "/v1/ask", json={"question": question, "session_id": session_id}
    )
    assert response.status_code == 200


def test_a_question_about_a_partial_answer_s_second_point_has_that_point(
    seen: list[tuple[Turn, ...]],
) -> None:
    ask(FIRST, "s-partial")
    ask(FOLLOW_UP, "s-partial")
    [turn] = seen[1]
    assert turn.question == FIRST
    assert SECOND_POINT in turn.answer  # the surviving claim the follow-up asks about
    assert "What is said of the invented river?" in turn.answer  # its part
    assert turn.answer.startswith(NOTICE)  # and that the answer was partial
    assert "Invented Veda 1.2.4 · Work A" in turn.answer  # the source code built for it
    # The understand step reads all of it: within its limit, nothing of the answer is cut.
    assert len(turn.answer) <= MAX_ANSWER_CHARS
    sent = user_message(FOLLOW_UP, seen[1])
    assert SECOND_POINT in sent and NOTICE in sent


def test_an_approved_partial_answer_is_remembered_whole_too(
    seen: list[tuple[Turn, ...]],
) -> None:
    approved = demo.approved_partial(demo.REQUEST_ID, AskRecord(request_id="r", question="q"))
    ANSWERS[FIRST] = approved
    ask(FIRST, "s-approved")
    ask(FOLLOW_UP, "s-approved")
    [turn] = seen[1]
    assert SECOND_POINT in turn.answer and turn.answer.startswith(NOTICE)


def test_an_answer_with_no_sentence_is_remembered_by_its_fixed_text(
    seen: list[tuple[Turn, ...]],
) -> None:
    declined = demo.other_endings()["not_found"]
    ANSWERS[FIRST] = declined
    ask(FIRST, "s-declined")
    ask(FOLLOW_UP, "s-declined")
    [turn] = seen[1]
    assert turn.answer == "This invented reply stands in for the fixed not-found text."


def test_a_clarifying_question_is_remembered_as_the_question_asked(
    seen: list[tuple[Turn, ...]],
) -> None:
    ANSWERS[FIRST] = demo.other_endings()["clarify"]
    ask(FIRST, "s-clarify")
    ask(FOLLOW_UP, "s-clarify")
    [turn] = seen[1]
    assert turn.answer == "Which invented lamp do you mean?"
