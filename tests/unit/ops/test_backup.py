"""Backups and the restore test (D3.4): the parts that need no database. Invented data only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vedic.ops import backup


def test_every_table_must_come_back_and_ops_may_have_grown() -> None:
    kept = {"lib.mantras": 10, "kb.sets": 5, "ops.ask_log": 3, "qa.review_log": 1}
    assert backup.compare_tables(kept, dict(kept)) == []
    assert backup.compare_tables(kept, {**kept, "ops.ask_log": 4}) == []  # written during the dump
    assert backup.compare_tables(kept, {**kept, "ops.ask_log": 2}) == [
        "ops.ask_log: 2 rows, fewer than the 3 counted"
    ]
    assert backup.compare_tables(kept, {**kept, "lib.mantras": 11}) == [
        "lib.mantras: 11 rows, not 10"
    ]
    missing = {k: v for k, v in kept.items() if k != "kb.sets"}
    assert backup.compare_tables(kept, missing) == ["kb.sets: missing"]


def make_backups(tmp_path: Path, names: list[str]) -> None:
    for name in names:
        folder = tmp_path / "backups" / name
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "backups" / "unfinished").mkdir()  # no manifest: never counted, never removed


def test_the_newest_backups_are_kept_and_the_older_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup, "backups_dir", lambda: tmp_path / "backups")
    make_backups(tmp_path, ["20261128-000000", "20261129-000000", "20261130-000000"])
    assert backup.latest().name == "20261130-000000"
    assert backup.prune(2) == ["20261128-000000"]
    left = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert left == ["20261129-000000", "20261130-000000", "unfinished"]


def test_no_backup_is_a_plain_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backup, "backups_dir", lambda: tmp_path / "none")
    with pytest.raises(backup.BackupError):
        backup.latest()


def test_the_report_holds_numbers_and_names_each_problem() -> None:
    manifest = {
        "seconds": 12.5,
        "files": {"postgres.dump": {"bytes": 2_000_000}, "qdrant/c.snapshot": {"bytes": 1_000_000}},
    }
    result = {
        "backup": "20261130-000000",
        "checked": "2026-11-30T12:00:00+00:00",
        "files_changed": [],
        "postgres": {"tables": 18, "rows": 12345, "problems": [], "seconds": 30.0},
        "qdrant": {"collections": 1, "vectors_compared": 5, "problems": ["c: 9 points, not 10"],
                   "seconds": 4.0},
        "passed": False,
    }  # fmt: skip
    body = backup.report(result, manifest)
    assert "**FAILED**" in body and "3.0 MB" in body and "12,345 rows" in body
    assert "- c: 9 points, not 10" in body and "removed after" in body
    json.dumps(result)  # the report's JSON twin is plain data
