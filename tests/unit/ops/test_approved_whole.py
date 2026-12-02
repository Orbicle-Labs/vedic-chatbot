"""Audit item 2.1: an approved answer is stored, read and served whole, or not served at all.

Old rows are read safely: one that cannot be read, or that lost its numbers or its decision,
is left out of the match and named on the review screen. Invented text only."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from vedic.ops import approved

CITED = {
    "text": "An invented lamp is lit at dawn.",
    "citations": [{"passage_id": "p1", "cited_text": "lamp", "start_block": 0, "end_block": 1}],
}
REFERENCE = {"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented Veda 1.1.1"}
WHOLE: dict[str, Any] = {
    "sentences": [{"sentence": CITED, "works": ["w1"], "part": None}],
    "parts": [],
    "references": [REFERENCE],
    "related": [],
    "reference_numbers": {"p1": 1},
    "decision": "partial",
    "language": "en",
    "fixed_text": "An invented partial notice.",
}


def row(answer_id: str, answer: Any, decision: str = "partial", **more: Any) -> dict[str, Any]:
    return {
        "approved_answer_id": answer_id,
        "question": "When is the invented lamp lit?",
        "language": "en",
        "decision": decision,
        "status": "approved",
        "answer": answer,
        "vector": [1.0, 0.0],
        "created": datetime(2026, 12, 1, tzinfo=UTC),
        "decided": datetime(2026, 12, 1, tzinfo=UTC),
        **more,
    }


UNNUMBERED = {**WHOLE, "reference_numbers": {}}
UNCITED = {**WHOLE, "sentences": [{"sentence": {"text": "No source.", "citations": []}}]}
BROKEN = {**WHOLE, "sentences": [{"no_sentence": True}]}


def test_a_whole_row_keeps_its_numbers_its_decision_and_its_notice() -> None:
    answer, why = approved.servable(row("a1", WHOLE))
    assert why is None
    assert answer.reference_numbers == {"p1": 1}
    assert answer.decision == "partial" and answer.notice == "An invented partial notice."


@pytest.mark.parametrize(
    ("answer", "decision", "why"),
    [
        (UNNUMBERED, "partial", "citation_unnumbered"),
        (UNCITED, "answered", "sentence_uncited"),
        (BROKEN, "answered", "unreadable:KeyError"),
        (WHOLE, "approved", "decision_unknown"),  # approved again from a served answer, long ago
    ],
)
def test_a_row_that_cannot_be_served_whole_says_why(
    answer: dict[str, Any], decision: str, why: str
) -> None:
    assert approved.servable(row("a1", answer, decision)) == (None, why)


async def test_the_store_serves_only_whole_rows_and_never_raises_on_an_old_one() -> None:
    store = approved.DbApprovedStore()
    rows = [row("broken", BROKEN), row("unnumbered", UNNUMBERED), row("whole", WHOLE)]
    store._approved = lambda: rows  # type: ignore[method-assign]
    found = await store.nearest([1.0, 0.0], 3)
    assert [a.approved_answer_id for a, _ in found] == ["whole"]


def test_the_review_screen_names_an_approved_answer_that_is_not_served() -> None:
    summary = approved._summary_of_answer(row("a1", UNNUMBERED), 0)
    assert summary["unservable"] == "citation_unnumbered"
    assert approved._summary_of_answer(row("a2", WHOLE), 0)["unservable"] is None


def asked(shown: dict[str, Any], decision: str = "partial") -> dict[str, Any]:
    return {
        "request_id": "req-invented",
        "question": "When is the invented lamp lit?",
        "language": "en",
        "decision": decision,
        "shown": shown,
        "earlier": [],
        "record": {},
    }


def test_approval_refuses_an_answer_it_could_not_serve_before_paying_for_a_vector() -> None:
    embedded: list[str] = []
    with pytest.raises(approved.ReviewError) as refused:
        approved.approved_values(asked(UNCITED), embed_question=embedded.append)
    assert refused.value.key == "unservable" and embedded == []
    assert refused.value.why == "sentence_uncited"


def test_an_answer_served_as_approved_is_stored_with_the_decision_it_was_approved_with() -> None:
    shown = {**WHOLE, "decision": "approved", "original_decision": "partial"}
    values = approved.approved_values(asked(shown, "approved"), embed_question=lambda q: [1.0])
    assert values["decision"] == "partial" and values["vector"] == [1.0]
    assert values["status"] == "approved" and values["source_request_id"] == "req-invented"


def test_identity_counts_the_answers_served_and_hashes_their_ids_and_times() -> None:
    store = approved.DbApprovedStore()
    rows = [row("whole", WHOLE), row("unnumbered", UNNUMBERED)]
    store._all_approved = lambda: rows  # type: ignore[method-assign]
    first = store.identity()
    assert first["answers"] == 1 and len(first["sha"]) == 12
    assert "lamp" not in str(first)  # no text
    rows.reverse()
    assert store.identity() == first  # sorted: the order read does not matter
    rows.append(row("other", WHOLE))
    assert store.identity()["sha"] != first["sha"]


def test_identity_never_raises() -> None:
    store = approved.DbApprovedStore()

    def down() -> list[dict[str, Any]]:
        raise OSError("the invented database is down")

    store._all_approved = down  # type: ignore[method-assign]
    assert store.identity() == {"answers": None, "sha": None, "error": "OSError"}


async def test_nearest_stops_at_k_whole_answers_and_names_a_bad_row_once_per_read() -> None:
    from structlog.testing import capture_logs

    store = approved.DbApprovedStore()
    good, bad = row("whole", WHOLE), row("unnumbered", UNNUMBERED, vector=[0.0, 1.0])
    store._approved = lambda: [good, bad]  # type: ignore[method-assign]
    with capture_logs() as logs:
        for _ in range(3):  # the bad row ranks below the one answer asked for: never read
            assert [a.approved_answer_id for a, _ in await store.nearest([1.0, 0.0], 1)] == [
                "whole"
            ]
    assert not [e for e in logs if e["event"] == "approved_unservable"]
    with capture_logs() as logs:
        for _ in range(3):  # now it ranks first: named once, not on every question
            found = await store.nearest([0.0, 1.0], 1)
            assert [a.approved_answer_id for a, _ in found] == ["whole"]
    named = [e for e in logs if e["event"] == "approved_unservable"]
    assert [(e["approved_answer_id"], e["why"]) for e in named] == [
        ("unnumbered", "citation_unnumbered")
    ]
    store.forget()  # a new read of the table names it again, once
    with capture_logs() as logs:
        await store.nearest([0.0, 1.0], 1)
        await store.nearest([0.0, 1.0], 1)
    assert len([e for e in logs if e["event"] == "approved_unservable"]) == 1
