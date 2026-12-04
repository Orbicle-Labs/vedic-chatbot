"""POST /v1/report (for session X's task X1.3): a visitor's report on an answer, stored in
ops.feedback. The store is a fake: no database. Invented text only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vedic.api.app import app
from vedic.guard.limits import Limits, RateLimiter


@pytest.fixture
def stored() -> Iterator[list[dict[str, Any]]]:
    """The reports the fake store took, and a generous limiter, for one test."""
    reports: list[dict[str, Any]] = []

    def store(request_id: str, kind: str, *, session_id: str | None, note: str | None) -> int:
        reports.append(
            {"request_id": request_id, "kind": kind, "session": session_id, "note": note}
        )
        return len(reports)

    saved = app.state.feedback, app.state.report_limits
    app.state.feedback = store
    app.state.report_limits = RateLimiter(Limits(1000, 1000, 1000))
    yield reports
    app.state.feedback, app.state.report_limits = saved


@pytest.fixture
def redacting() -> Iterator[None]:
    """D-67's redaction switched on for one test (privacy.redact_contacts), then back."""
    saved = app.state.redact_contacts
    app.state.redact_contacts = True
    yield
    app.state.redact_contacts = saved


def test_a_report_is_stored_and_its_id_returned(stored: list[dict[str, Any]]) -> None:
    body = {"request_id": "req-1", "kind": "wrong", "note": "An invented note.", "session_id": "s1"}
    response = TestClient(app).post("/v1/report", json=body)
    assert response.status_code == 201 and response.json() == {"id": 1}
    assert stored == [
        {"request_id": "req-1", "kind": "wrong", "session": "s1", "note": "An invented note."}
    ]


def test_a_reports_note_is_stored_as_typed_since_the_lead_reversed_d67(
    stored: list[dict[str, Any]],
) -> None:
    # D-71: invented details only; privacy.redact_contacts is off.
    note = "Wrong source. Write to an.invented@example.test or call +91 00000 00000."
    body = {"request_id": "req-3", "kind": "wrong", "note": note}
    assert TestClient(app).post("/v1/report", json=body).status_code == 201
    assert stored[-1]["note"] == note


def test_a_reports_note_is_stored_with_its_contact_details_redacted_when_the_setting_is_on(
    stored: list[dict[str, Any]], redacting: None
) -> None:
    # D-67 (#229), switched on again: invented details only; the note as typed is never stored.
    note = "Wrong source. Write to an.invented@example.test or call +91 00000 00000."
    body = {"request_id": "req-2", "kind": "wrong", "note": note}
    assert TestClient(app).post("/v1/report", json=body).status_code == 201
    assert stored[-1]["note"] == "Wrong source. Write to [e-mail] or call [phone]."


@pytest.mark.parametrize(
    "body",
    [
        {"request_id": "req-1", "kind": "rude"},
        {"request_id": "req 1", "kind": "wrong"},
        {"request_id": "req-1", "kind": "other", "note": "x" * 501},
        {"request_id": "req-1", "kind": "other", "extra": "no"},
    ],
)
def test_a_bad_report_is_refused_with_422(stored: list[dict[str, Any]], body: Any) -> None:
    assert TestClient(app).post("/v1/report", json=body).status_code == 422
    assert stored == []


def test_reports_have_their_own_rate_limit(stored: list[dict[str, Any]]) -> None:
    app.state.report_limits = RateLimiter(Limits(1, 100, 100))
    client = TestClient(app)
    assert client.post("/v1/report", json={"request_id": "r1", "kind": "other"}).status_code == 201
    refused = client.post("/v1/report", json={"request_id": "r2", "kind": "other"})
    assert refused.status_code == 429 and "Retry-After" in refused.headers
    assert len(stored) == 1


def test_a_store_that_is_down_gives_503_and_no_detail(stored: list[dict[str, Any]]) -> None:
    def broken(*args: Any, **kwargs: Any) -> int:
        raise OSError("an invented failure")

    app.state.feedback = broken
    response = TestClient(app).post("/v1/report", json={"request_id": "r1", "kind": "other"})
    assert response.status_code == 503
    assert "invented failure" not in response.text
