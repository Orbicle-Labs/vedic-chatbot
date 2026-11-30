"""How long what a visitor typed is kept (D3.4). Invented rows only; no database."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from vedic.answer.pipeline import AskRecord
from vedic.ops import asklog, retention

# Every field of session C's AskRecord, placed: removed after the days, or kept. A new field
# fails this test until it is placed here and, if it holds what a visitor typed, in
# retention.RECORD_TEXT.
KEPT = {
    "request_id",
    "mode",
    "may_pay",
    "detailed",
    "approved_by",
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
    "deep_parts",
    "deep_check",
    "list_kind",
    "list_name",  # a stored name from the library, not the visitor's words
    "list_count",
    "list_rows",
    "list_sha",
}


def test_every_field_of_the_ask_record_is_either_removed_or_kept() -> None:
    fields = set(AskRecord.model_fields)
    removed = set(retention.RECORD_TEXT)
    assert removed <= fields
    assert fields - removed == KEPT, "place the new field in KEPT or in retention.RECORD_TEXT"


def test_a_record_after_removal_still_loads() -> None:
    record = AskRecord(request_id="r1", question="An invented question?", forms=("a", "b"))
    after = {**record.model_dump(mode="json"), **retention.RECORD_TEXT}
    loaded = AskRecord.model_validate(after)
    assert loaded.question == "" and loaded.forms == () and loaded.standalone_question is None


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


def test_a_missing_file_has_nothing_due(tmp_path: Path) -> None:
    assert retention.count_file(NOW, tmp_path / "none.jsonl") == (0, 0)
    assert retention.apply_file(NOW, tmp_path / "none.jsonl") == 0


def test_the_question_log_file_keeps_what_the_answer_ran_on(tmp_path: Path) -> None:
    path = tmp_path / "ask_log.jsonl"
    record = AskRecord(request_id="r1", question="An invented question?")
    asklog.append("r1", "s1", record, path, versions={"git": "abc", "config_sha": "x"})
    row = json.loads(path.read_text(encoding="utf-8"))
    assert row["versions"] == {"git": "abc", "config_sha": "x"}
