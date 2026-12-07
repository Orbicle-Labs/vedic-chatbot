"""Liveness and readiness (the lead's audit of 2 Dec, sections 5.5 and 5.3): /healthz says the
process is up, /readyz says whether a question can be answered and with what, and a slow
database holds up one answer, never the others. Fakes and invented text only."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from vedic.api import demo, ready
from vedic.api.app import app
from vedic.guard import content
from vedic.guard.limits import Limits, RateLimiter
from vedic.llm import ledger
from vedic.ops import asklog

ARMS = ["exact_mantra", "kw_passage", "dense_passage", "kw_roman"]
STATE = ("pipeline", "wired", "db_ping", "mode", "audit", "limits", "feedback")


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """A wired service that is ready: every test changes one thing and puts nothing back."""
    monkeypatch.setenv("VEDIC_ASK_LOG", str(tmp_path / "ask_log.jsonl"))
    monkeypatch.setattr(ready, "enabled_arms", lambda pipeline=None: list(ARMS))
    saved = {name: getattr(app.state, name) for name in STATE}
    app.state.pipeline = demo.invented_pipeline
    app.state.wired = {"scope": "mini", "arms": list(ARMS)}
    app.state.db_ping = lambda: None
    app.state.mode = lambda: "normal"
    app.state.limits = RateLimiter(Limits(1000, 1000, 1000))
    app.state.audit = lambda request_id, session_id, earlier, record, shown=None: asklog.append(
        request_id, session_id, record, earlier=earlier
    )
    yield app.state
    for name, value in saved.items():
        setattr(app.state, name, value)


def readyz() -> tuple[int, dict[str, Any]]:
    response = TestClient(app).get("/readyz")
    return response.status_code, response.json()


def test_a_wired_service_with_its_database_and_every_arm_is_ready(state: Any) -> None:
    code, body = readyz()
    assert code == 200
    assert (body["ready"], body["status"], body["problems"]) == (True, "ready", [])
    assert (body["pipeline"], body["scope"], body["database"]) == (True, "mini", "ok")
    assert (body["mode"], body["may_pay"], body["search"]) == ("normal", True, "dense")
    assert body["arms"] == {"wired": ARMS, "enabled": ARMS, "missing": []}
    # The content guard says of itself that it is absent (pinned here, as on a machine without
    # the filter's model, #168). It is shown, and does not make the service unready.
    assert body["guard"]["ready"] is False and body["guard"]["guard"] == "absent"


class Scorer:
    """A stand-in for the injection filter's model."""

    name = "fake-filter"

    def score(self, text: str) -> float:
        return 0.1


def test_a_loaded_filter_shows_its_name_and_threshold(
    state: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(content, "_CURRENT", content.ClassifierGuard(Scorer(), 0.7))
    code, body = readyz()
    assert code == 200 and body["ready"] is True
    assert body["guard"] == {"ready": True, "guard": "fake-filter", "detail": "threshold 0.7"}


def test_the_process_can_be_up_and_not_ready(state: Any) -> None:
    """Before 2 Dec /healthz was the only check, and it answers ok in every case below."""
    state.pipeline, state.wired = None, None
    code, body = readyz()
    assert code == 503 and body["ready"] is False and body["status"] == "not_ready"
    assert body["problems"] == ["pipeline_not_wired"] and body["search"] == "none"
    assert TestClient(app).get("/healthz").json()["status"] == "ok"
    assert TestClient(app).post("/v1/ask", json={"question": "x"}).status_code == 501


def test_a_database_that_is_gone_makes_the_service_not_ready(state: Any) -> None:
    def gone() -> None:
        raise ConnectionError("an invented failure that must not be quoted")

    state.db_ping = gone
    code, body = readyz()
    assert code == 503 and body["database"] == "unreachable"
    assert body["problems"] == ["database_unreachable"]
    assert "invented" not in str(body)  # the class goes to the log, the text nowhere
    assert TestClient(app).get("/healthz").status_code == 200


async def test_a_database_that_hangs_is_a_timeout_and_holds_nothing_else_up(state: Any) -> None:
    released = threading.Event()

    def hangs() -> None:
        released.wait(10)

    state.db_ping = hangs
    try:
        body = await ready.check(app.state, enabled=ARMS, timeout_s=0.05)
    finally:
        released.set()
    assert body["ready"] is False and body["database"] == "timeout"
    assert body["problems"] == ["database_timeout"]


def test_a_dense_arm_that_was_not_wired_is_said_as_a_lexical_fallback(state: Any) -> None:
    state.wired = {"scope": "full", "arms": ["exact_mantra", "kw_passage", "kw_roman"]}
    code, body = readyz()
    # It still answers, from exact and keyword search alone: ready, and an operator can see it.
    assert code == 200 and body["ready"] is True and body["status"] == "degraded"
    assert body["search"] == "lexical_fallback" and body["scope"] == "full"
    assert body["arms"]["missing"] == ["dense_passage"]
    assert body["problems"] == ["arm_not_wired:dense_passage"]


def test_a_missing_question_arm_beside_the_passage_vectors_keeps_the_search_dense(
    state: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The full library on the server, 7 Dec: no sets, so dense_question is not wired (#38),
    while dense_passage is. Its answers use vectors, so it is no lexical fallback; the
    missing arm is named, and the service is degraded."""
    monkeypatch.setattr(ready, "enabled_arms", lambda pipeline=None: [*ARMS, "dense_question"])
    state.wired = {"scope": "full", "arms": list(ARMS)}
    code, body = readyz()
    assert code == 200 and body["ready"] is True and body["status"] == "degraded"
    assert body["search"] == "dense"
    assert body["arms"]["missing"] == ["dense_question"]
    assert body["problems"] == ["arm_not_wired:dense_question"]


def test_without_the_exact_or_the_keyword_arm_no_question_can_be_searched(state: Any) -> None:
    state.wired = {"scope": "mini", "arms": ["exact_mantra"]}
    code, body = readyz()
    assert code == 503 and body["search"] == "none"
    assert "arm_missing:kw_passage" in body["problems"]


@pytest.mark.parametrize(
    ("mode", "capped", "code", "status", "named"),
    [
        ("approved_only", False, 200, "degraded", ["mode_approved_only"]),
        ("approved_only", True, 200, "degraded", ["mode_approved_only", "daily_cap_reached"]),
        ("passages_only", False, 200, "degraded", ["mode_passages_only"]),
        ("off", False, 503, "not_ready", ["mode_off"]),
    ],
)
def test_the_operating_mode_is_named_and_only_off_is_not_ready(
    state: Any, mode: str, capped: bool, code: int, status: str, named: list[str]
) -> None:
    class Reader:
        def __init__(self) -> None:
            self.capped = capped

        def __call__(self) -> str:
            return mode

    state.mode = Reader()
    got, body = readyz()
    assert (got, body["status"], body["mode"]) == (code, status, mode)
    assert body["problems"] == named and body["may_pay"] is not capped


def test_a_mode_reader_that_fails_reads_as_the_safe_side(state: Any) -> None:
    def broken() -> str:
        raise RuntimeError("an invented failure")

    state.mode = broken
    code, body = readyz()
    assert code == 200 and body["mode"] == "approved_only"


def test_the_api_notes_what_was_wired_at_its_start(
    state: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.api import wiring

    class Services:
        arms = ("exact_mantra", "kw_passage")

    async def live(scope: str, approved: Any = None, on_services: Any = None, **_: Any) -> Any:
        on_services(Services())
        return demo.invented_pipeline

    monkeypatch.setattr(wiring, "live_pipeline", live)
    monkeypatch.setenv(wiring.SCOPE_ENV, "full")
    state.pipeline, state.wired = None, None
    with TestClient(app) as client:
        body = client.get("/readyz").json()
    assert body["scope"] == "full" and body["arms"]["wired"] == ["exact_mantra", "kw_passage"]
    assert body["search"] == "lexical_fallback" and body["ready"] is True


# ---------------------------------------------------------------- a slow database (5.3)


async def test_a_slow_audit_write_does_not_hold_up_another_request(state: Any) -> None:
    """The audit row is written to the database when an answer ends. Until 2 Dec it was
    written on the event loop, so one slow write stopped every other visitor's stream and
    every other request for as long as it took."""
    other_done = threading.Event()
    waited: list[bool] = []

    def slow_audit(*args: Any, **kwargs: Any) -> None:
        # The database is slow. Did another request get through meanwhile?
        waited.append(other_done.wait(5))

    state.audit = slow_audit
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

        async def answer() -> httpx.Response:
            return await client.post("/v1/ask", json={"question": demo.QUESTION})

        async def unrelated() -> httpx.Response:
            await asyncio.sleep(0.05)  # let the answer reach its audit write first
            try:
                return await client.get("/healthz")
            finally:
                other_done.set()

        asked, health = await asyncio.gather(answer(), unrelated())
    assert health.status_code == 200 and asked.status_code == 200
    assert waited == [True]  # the other request finished while the write was still waiting
    assert "event: done" in asked.text  # and the slow answer still ended whole


async def test_a_slow_report_write_does_not_hold_up_another_request(state: Any) -> None:
    other_done = threading.Event()
    waited: list[bool] = []

    def slow_feedback(request_id: str, kind: str, **more: Any) -> int:
        waited.append(other_done.wait(5))
        return 7

    state.feedback = slow_feedback
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

        async def report() -> httpx.Response:
            return await client.post("/v1/report", json={"request_id": "r1", "kind": "unclear"})

        async def unrelated() -> httpx.Response:
            await asyncio.sleep(0.05)
            try:
                return await client.get("/healthz")
            finally:
                other_done.set()

        reported, health = await asyncio.gather(report(), unrelated())
    assert (reported.status_code, reported.json()) == (201, {"id": 7})
    assert health.status_code == 200 and waited == [True]


# ---------------------------------------------------------------- a question's calls (5.2)


def test_every_call_of_a_question_is_tagged_with_its_request_id_and_nothing_is_kept(
    state: Any,
) -> None:
    seen: list[str | None] = []

    async def pipeline(question: str, request_id: str, earlier: Any = (), **how: Any) -> Any:
        seen.append(ledger._TAG.get())  # what a model call made here would be tagged with
        async for event in demo.invented_pipeline(question, request_id):
            yield event

    state.pipeline = pipeline
    response = TestClient(app).post("/v1/ask", json={"question": demo.QUESTION})
    assert response.status_code == 200
    assert seen == [response.headers["x-request-id"]]
    assert response.headers["x-request-id"] not in ledger._SPENT_BY_TAG  # no sum left behind
