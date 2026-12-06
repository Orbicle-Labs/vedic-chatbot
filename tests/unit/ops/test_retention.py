"""How long what a visitor typed is kept (D3.4). Invented rows only; no database."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from vedic.answer.pipeline import AskRecord
from vedic.ops import asklog, auditcheck, retention

# Every field of session C's AskRecord, placed: removed after the days, or kept. A new field
# fails this test until it is placed here and, if it holds what a visitor typed, in
# retention.RECORD_TEXT.
KEPT = {
    "request_id",
    "mode",
    "may_pay",
    "detailed",
    "approved_by",
    "approved_decision",
    # audit 6.1: timings, reads and calls, no visitor text
    "ms_to_first_sentence",
    "ms_to_end",
    "stage_docs",
    "stage_chars",
    "paid_calls",
    "retries",
    "cache_read_tokens",
    "prefetch_discarded",
    "deadline_stage",  # audit 6.4: the stage the request deadline cut
    "asks_harm",  # #222: understand v7's flag, a yes or no, no visitor text
    "selector_doubted",  # C's selector-doubt measure: a yes or no, no visitor text
    "selector_missing",  # #363: the selector named a missing part, a yes or no, never the words
    "part_ms",  # M2: each deep part's time to show, in ms, no visitor text
    "route",
    "language",
    "candidate_ids",
    "selected_ids",
    "read_ids",
    "pool_arms",
    "selected_arms",
    "decision",
    "sentences_written",
    "sentences_shown",
    "gap_reported",
    "dropped",
    "support",
    "references",
    "call_ids",
    "cost_usd",
    "stage_ms",
    "error",
    "deep_mantras",
    "deep_topics",  # #361: topic IDs of session A's list, never the visitor's words
    "deep_parts",
    "deep_check",
    "list_kind",
    "list_name",  # a stored name from the library, not the visitor's words
    "list_count",
    "list_rows",
    "list_sha",
    "calls_ended",  # "<stage>.<kind>" -> paid calls cut off: counts, no visitor text
    # D-78, the summary on top: its outcome, counts and time, never its text
    "summary_outcome",
    "summary_written",
    "summary_dropped",
    "summary_ms",
}


def test_every_field_of_the_ask_record_is_either_removed_or_kept() -> None:
    fields = set(AskRecord.model_fields)
    removed = set(retention.RECORD_TEXT)
    assert removed <= fields
    assert fields - removed == KEPT, "place the new field in KEPT or in retention.RECORD_TEXT"


def test_a_record_after_removal_still_loads() -> None:
    record = AskRecord.model_validate(
        {
            "request_id": "r1",
            "question": "An invented question?",
            "forms": ["a", "b"],
            "summary": [{"text": "An invented summary.", "rests_on": [1]}],
            "summary_outcome": "shown",
        }
    )
    assert len(record.summary) == 1
    after = {**record.model_dump(mode="json"), **retention.RECORD_TEXT}
    loaded = AskRecord.model_validate(after)
    assert loaded.question == "" and loaded.forms == () and loaded.standalone_question is None
    assert loaded.summary == ()  # D-78: the summary on top goes with the question
    assert loaded.summary_outcome == "shown"  # its outcome stays


def test_the_days_come_from_config_and_must_be_one_or_more() -> None:
    assert retention.keep_days() == 90  # config/app.yaml
    assert retention.keep_days({"logging": {"keep_question_text_days": 30}}) == 30
    with pytest.raises(ValueError):
        retention.keep_days({"logging": {"keep_question_text_days": 0}})


NOW = datetime(2026, 12, 1, tzinfo=UTC)


def write_file(path: Path) -> None:
    rows = [
        ("old", "2026-08-01T10:00:00.000+00:00"),
        ("new", "2026-11-30T10:00:00.000+00:00"),
    ]
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for request_id, ts in rows:
            record = AskRecord(
                request_id=request_id,
                question=f"An invented question {request_id}?",
                forms=("an invented form",),
                standalone_question="An invented standalone question?",
                selected_ids=("p1",),
            )
            row = {
                "ts": ts,
                "request_id": request_id,
                "session_id": "s1",
                "earlier": [{"question": "An invented earlier question?", "answer": "x"}],
                "record": record.model_dump(mode="json"),
                "versions": {"git": "abc"},
            }
            handle.write(json.dumps(row) + "\n")


def test_the_file_loses_old_text_and_keeps_numbers_ids_and_new_rows(tmp_path: Path) -> None:
    path = tmp_path / "ask_log.jsonl"
    write_file(path)
    before = retention.cutoff(90, NOW)
    assert retention.count_file(before, path) == (1, 0)
    assert retention.apply_file(before, path) == 1
    old, new = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
    assert old["earlier"] == [] and old["text_removed"] is True
    assert old["record"]["question"] == "" and old["record"]["forms"] == []
    assert old["record"]["standalone_question"] is None
    assert old["record"]["selected_ids"] == ["p1"] and old["versions"] == {"git": "abc"}
    assert "invented question" not in json.dumps(old)
    assert new["record"]["question"] == "An invented question new?" and new["earlier"]
    assert retention.count_file(before, path) == (0, 0)
    assert retention.apply_file(before, path) == 0  # twice removes nothing more


def test_a_broken_line_is_kept_and_reported_and_never_stops_retention(tmp_path: Path) -> None:
    # C's point on #185: a line cut off mid-write must not keep the other lines' text alive.
    path = tmp_path / "ask_log.jsonl"
    write_file(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    broken = '{"ts": "2026-08-01T10:00:00.000+00:00", "request_id": "cut", "record": {"quest'
    path.write_text("\n".join([lines[0], broken, lines[1]]) + "\n", encoding="utf-8")
    before = retention.cutoff(90, NOW)
    assert retention.count_file(before, path) == (1, 1)
    assert retention.apply_file(before, path) == 1
    old, kept, new = path.read_text(encoding="utf-8").splitlines()
    assert json.loads(old)["text_removed"] is True
    assert kept == broken  # byte for byte, for a person to read
    assert json.loads(new)["request_id"] == "new"
    assert retention.count_file(before, path) == (0, 1)


def test_a_write_cut_inside_a_hindi_letter_is_kept_byte_for_byte(tmp_path: Path) -> None:
    # C's point on #189: the cut leaves bytes that are not UTF-8; retention must go on.
    path = tmp_path / "ask_log.jsonl"
    write_file(path)
    old, new = path.read_bytes().splitlines()
    cut = '{"ts": "2026-08-01T10:00:00.000+00:00", "q": "प्रश्न'.encode()[:-1]  # half a letter
    path.write_bytes(b"\n".join([old, cut, new]) + b"\n")
    before = retention.cutoff(90, NOW)
    assert retention.count_file(before, path) == (1, 1)
    assert retention.apply_file(before, path) == 1
    scrubbed, kept, untouched = path.read_bytes().splitlines()
    assert kept == cut and untouched == new
    assert json.loads(scrubbed)["text_removed"] is True
    assert [r["request_id"] for r in auditcheck.file_rows(path)] == ["old", "new"]


def test_a_row_after_a_cut_line_starts_on_its_own_line(tmp_path: Path) -> None:
    # C's point on #189: without it the next row is glued onto the cut one and lost.
    path = tmp_path / "ask_log.jsonl"
    path.write_bytes(b'{"ts": "2026-08-01T10:00:00.000+00:00", "request_id": "cut", "rec')
    record = AskRecord(request_id="r1", question="An invented question?")
    asklog.append("r1", "s1", record, path)
    cut, row = path.read_bytes().splitlines()
    assert cut.endswith(b'"rec') and json.loads(row)["request_id"] == "r1"


def test_a_missing_file_has_nothing_due(tmp_path: Path) -> None:
    assert retention.count_file(NOW, tmp_path / "none.jsonl") == (0, 0)
    assert retention.apply_file(NOW, tmp_path / "none.jsonl") == 0


def test_the_question_log_file_keeps_what_the_answer_ran_on(tmp_path: Path) -> None:
    path = tmp_path / "ask_log.jsonl"
    record = AskRecord(request_id="r1", question="An invented question?")
    asklog.append("r1", "s1", record, path, versions={"git": "abc", "config_sha": "x"})
    row = json.loads(path.read_text(encoding="utf-8"))
    assert row["versions"] == {"git": "abc", "config_sha": "x"}


def test_a_question_holding_a_line_separator_stays_one_row(tmp_path: Path) -> None:
    # C's point on #191: str.splitlines() also splits at U+2028, U+2029 and U+0085, which
    # json.dumps(ensure_ascii=False) leaves raw; the good row became two broken lines for good.
    path = tmp_path / "ask_log.jsonl"
    write_file(path)
    for mark in ("\u2028", "\u2029", "\u0085"):
        record = AskRecord(request_id=f"r{ord(mark)}", question=f"An invented{mark}question?")
        asklog.append(record.request_id, "s1", record, path)
    before = retention.cutoff(90, NOW)
    assert retention.count_file(before, path) == (1, 0)
    assert retention.apply_file(before, path) == 1
    assert retention.count_file(before, path) == (0, 0)
    ids = [r["request_id"] for r in auditcheck.file_rows(path)]
    assert ids == ["old", "new", "r8232", "r8233", "r133"]
    assert auditcheck.file_rows(path)[2]["record"]["question"] == "An invented\u2028question?"
