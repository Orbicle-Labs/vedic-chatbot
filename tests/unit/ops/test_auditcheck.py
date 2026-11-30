"""The audit trail's own check (D3.4): what it calls a problem. No database here."""

from __future__ import annotations

import json
from pathlib import Path

from vedic.ops import auditcheck


def report(**changes: object) -> auditcheck.Report:
    values: dict[str, object] = {
        "rows": 3,
        "by_decision": {"answered": 2, "declined": 1},
        "errors": {},
        "usd": 0.05,
        "no_record": 0,
        "no_versions": 0,
        "answered_not_shown": 0,
        "reports": 1,
    }
    values.update(changes)
    return auditcheck.Report(**values)  # type: ignore[arg-type]


def test_a_whole_trail_has_no_problem() -> None:
    assert report().problems() == []


def test_each_gap_in_the_trail_is_named_with_its_count() -> None:
    problems = report(
        no_record=1,
        no_versions=2,
        answered_not_shown=3,
        reports_without_row=[7],
        file_only=["r1", "r2"],
    ).problems()
    assert problems == [
        "1 rows without a record",
        "2 rows without versions",
        "3 answered rows without the answer as shown",
        "1 reports about a question with no row",
        "2 rows only in the question log file",
    ]


def test_the_file_rows_are_read_line_by_line(tmp_path: Path) -> None:
    path = tmp_path / "ask_log.jsonl"
    rows = [{"request_id": "r1", "ts": "2026-11-30T10:00:00+00:00"}, {"request_id": "r2"}]
    text = "".join(json.dumps(r) + "\n" for r in rows) + "\n" + '{"request_id": "cut\n'
    path.write_text(text, encoding="utf-8")
    assert [r["request_id"] for r in auditcheck.file_rows(path)] == ["r1", "r2"]  # cut skipped
    assert auditcheck.file_rows(tmp_path / "none.jsonl") == []
