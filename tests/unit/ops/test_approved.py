"""The committee's answers (D2.5): the shapes, the store's match and the numbers. Invented text."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from vedic.ops import approved

SENTENCE = {
    "text": "An invented lamp is lit at dawn.",
    "citations": [
        {"passage_id": "p1", "cited_text": "invented lamp", "start_block": 0, "end_block": 0}
    ],
}
REFERENCE = {"mantra_id": "rig/1/1/1", "work_id": "w1", "display": "Invented Veda 1.1.1"}
ANSWER: dict[str, Any] = {
    "sentences": [{"sentence": SENTENCE, "works": ["w1"], "part": None}],
    "parts": [],
    "references": [REFERENCE],
    "related": [],
    "reference_numbers": {"p1": 1, "p-gone": 2},
    "language": "en",
}


def test_an_answer_is_drawn_in_the_review_screen_s_shapes() -> None:
    [sentence] = approved.review_sentences(ANSWER)
    assert sentence == {
        "text": SENTENCE["text"],
        "part": None,
        "works": ["w1"],
        "citations": [{"passage_id": "p1", "cited_text": "invented lamp"}],
    }
    read = lambda ids: {"p1": SimpleNamespace(text="An invented stored passage.")}  # noqa: E731
    passages = approved.cited_passages(ANSWER, read)
    # a number with no reference, or a passage the library no longer holds, is left out
    assert passages == [
        {"passage_id": "p1", "reference": REFERENCE, "text": "An invented stored passage."}
    ]


def test_a_stored_answer_is_session_c_s_approved_answer() -> None:
    row = {
        "approved_answer_id": "a1",
        "question": "When is the invented lamp lit?",
        "language": "en",
        "answer": ANSWER,
    }
    answer = approved.approved_answer(row)
    assert answer.approved_answer_id == "a1" and answer.language == "en"
    assert answer.sentences[0].text == SENTENCE["text"]
    assert answer.references[0].display == "Invented Veda 1.1.1"
    assert answer.mantras == ()  # a row stored before M1 has no mantra line


def test_a_stored_answer_keeps_the_mantra_line_the_page_drew() -> None:
    line = {"mantra_id": "rig/1/1/1", "display": "Invented Veda 1.1.1", "text": "invented lu ma"}
    row = {
        "approved_answer_id": "a1",
        "question": "What does the invented mantra say?",
        "language": "en",
        "answer": {**ANSWER, "mantras": [line]},
    }
    [mantra] = approved.approved_answer(row).mantras
    assert (mantra.mantra_id, mantra.display, mantra.text) == (
        "rig/1/1/1",
        "Invented Veda 1.1.1",
        "invented lu ma",
    )
    # a line in a shape C's model does not take makes the row unreadable, never served
    bad = {**row, "answer": {**ANSWER, "mantras": [{**line, "extra": 1}]}}
    assert approved.servable(bad) == (None, "unreadable:ValidationError")


async def test_nearest_ranks_the_approved_answers_by_cosine() -> None:
    store = approved.DbApprovedStore()
    rows = [
        {
            "approved_answer_id": "near",
            "question": "q",
            "language": "en",
            "decision": "answered",
            "answer": ANSWER,
            "vector": [1.0, 0.0],
        },
        {
            "approved_answer_id": "far",
            "question": "q",
            "language": "en",
            "decision": "answered",
            "answer": ANSWER,
            "vector": [0.0, 1.0],
        },
    ]
    store._approved = lambda: rows  # type: ignore[method-assign]
    found = await store.nearest([0.9, 0.1], 2)
    assert [a.approved_answer_id for a, _ in found] == ["near", "far"]
    assert found[0][1] == pytest.approx(approved.cosine([0.9, 0.1], [1.0, 0.0]))
    assert approved.cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_the_numbers_count_days_stages_decisions_and_only_questions_asked_often() -> None:
    def asked(day: int, question: str, decision: str, ms: int) -> dict[str, Any]:
        return {
            "ts": datetime(2026, 11, day, 9, tzinfo=UTC),
            "question": question,
            "decision": decision,
            "record": {"stage_ms": {"search": ms}},
        }

    rows = [
        asked(30, "When is the invented lamp lit?", "answered", 100),
        asked(30, "when is  the invented lamp lit?", "approved", 200),
        asked(30, "When is the invented lamp lit?", "declined", 300),
        asked(29, "An invented one-off question?", "partial", 400),
        asked(20, "Outside the window?", "answered", 999),
    ]
    out = approved.summarise_numbers(rows, {date(2026, 11, 30): 0.5}, 2, date(2026, 11, 30))
    assert [d["date"] for d in out["per_day"]] == ["2026-11-29", "2026-11-30"]
    today = out["per_day"][1]
    assert (today["questions"], today["answered"], today["declined"], today["usd"]) == (
        3,
        2,
        1,
        0.5,
    )
    assert out["per_day"][0]["partial"] == 1
    assert out["stage_ms"] == [{"stage": "search", "count": 4, "p50": 250, "p90": 400}]
    assert {d["decision"]: d["count"] for d in out["decisions"]}["answered"] == 1
    # asked three times, in two spellings that fold together; the one-off stays out
    assert out["top_questions"] == {
        "min_count": 3,
        "items": [{"question": "When is the invented lamp lit?", "count": 3}],
    }


def test_forget_makes_the_next_nearest_match_read_the_table_again() -> None:
    store = approved.DbApprovedStore(cache_s=3600)
    store._at = 1.0  # as if read a moment ago
    store.forget()
    assert store._at is None


def test_an_item_shows_the_fixed_reply_a_visitor_saw() -> None:
    fixed = {"sentences": [], "references": [], "fixed_text": "Not found in the invented library."}
    detail = approved._detail({"id": "r1"}, fixed, [], [], lambda ids: {})
    assert detail["fixed_text"] == "Not found in the invented library."
    assert detail["sentences"] == [] and detail["passages"] == []
    assert detail["mantras"] == []  # no line above an answer that names no mantra


def test_an_item_shows_the_mantra_line_the_visitor_saw() -> None:
    # M1 (X): the committee approves what is later served, the line above the answer too.
    line = {"mantra_id": "rig/1/1/1", "display": "Invented Veda 1.1.1", "text": "An invented line."}
    shown = {"sentences": [], "references": [], "mantras": [line]}
    detail = approved._detail({"id": "r1"}, shown, [], [], lambda ids: {})
    assert detail["mantras"] == [line]


def test_a_decline_whose_writer_was_cut_off_is_no_decline_on_the_numbers_page() -> None:
    # X on #203: the share of declines counted a writer cut off before its first sentence.
    def asked(decision: str, ended: dict[str, int]) -> dict[str, Any]:
        record = {"stage_ms": {}, "calls_ended": ended}
        when = datetime(2026, 11, 30, 9, tzinfo=UTC)
        return {"ts": when, "question": "q", "decision": decision, "record": record}

    rows = [
        asked("declined", {}),
        asked("declined", {"write.Truncated": 1}),
        asked("declined", {"support.Refused": 1}),  # the writer finished: a real decline
        asked("partial", {"write.Truncated": 1}),  # sentences shown: still partial
    ]
    out = approved.summarise_numbers(rows, {}, 1, date(2026, 11, 30))
    day = out["per_day"][0]
    assert (day["declined"], day["other"], day["partial"]) == (2, 1, 1)
    counts = {d["decision"]: d["count"] for d in out["decisions"]}
    assert counts == {"declined": 2, approved.WRITER_CUT_OFF: 1, "partial": 1}
