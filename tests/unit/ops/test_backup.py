"""Backups and the restore test (D3.4): the parts that need no database. Invented data only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.llm import holds, ledger
from vedic.ops import backup

# Invented lines of the two money files beside the call log: IDs and amounts, no text.
CALL_LINE = '{"ts": "2026-12-02T10:00:00+00:00", "day": "2026-12-02", "cost_usd": 0.01}\n'
RELEASE_LINE = '{"ts": "2026-12-02T11:00:00+00:00", "key": "c1:1", "usd": 0.05, "by": "lead"}\n'


class NoCollections:
    """Stands in for Qdrant: a server with no collection."""

    def __enter__(self) -> NoCollections:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def get(self, url: str) -> Any:
        class Reply:
            def raise_for_status(self) -> Reply:
                return self

            def json(self) -> dict[str, Any]:
                return {"result": {"collections": []}}

        return Reply()


@pytest.fixture
def no_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A backup with an invented dump and no collection, into tmp_path, and the call log's
    folder in tmp_path/ops. Returns that folder."""
    ops = tmp_path / "ops"
    ops.mkdir()
    monkeypatch.setenv(ledger.LEDGER_ENV, str(ops / "llm_calls.jsonl"))
    monkeypatch.setattr(backup, "backups_dir", lambda: tmp_path / "backups")
    monkeypatch.setattr(backup, "table_counts", lambda database=backup.DATABASE: {"ops.x": 1})
    monkeypatch.setattr(backup, "container", lambda service="postgres": "invented")

    def run(args: Any, *, stdout: Any = None, stdin: Any = None) -> Any:
        if stdout is not None:
            stdout.write(b"an invented dump")
        return None

    monkeypatch.setattr(backup, "_run", run)
    monkeypatch.setattr(backup, "_qdrant", NoCollections)
    return ops


def test_a_backup_keeps_the_call_log_and_the_releases_by_hand_with_their_hashes(
    no_docker: Path,
) -> None:
    # A release by hand gives money back to the cap: its lasting line must outlive a lost disk.
    (no_docker / "llm_calls.jsonl").write_text(CALL_LINE, encoding="utf-8")
    holds.releases_path().write_text(RELEASE_LINE, encoding="utf-8")
    folder = backup.backup("20261202-000000")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for name, line in (("llm_calls.jsonl", CALL_LINE), ("llm_hold_releases.jsonl", RELEASE_LINE)):
        kept = folder / "ops" / name
        assert kept.read_text(encoding="utf-8") == line
        assert manifest["files"][f"ops/{name}"]["sha256"] == backup.sha256(kept)
    assert manifest["ops_absent"] == []
    assert backup.changed_files(folder, manifest) == []


def test_the_restore_check_fails_on_a_changed_or_missing_copy(
    no_docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (no_docker / "llm_calls.jsonl").write_text(CALL_LINE, encoding="utf-8")
    holds.releases_path().write_text(RELEASE_LINE, encoding="utf-8")
    folder = backup.backup("20261202-000000")
    quiet = {"problems": []}
    monkeypatch.setattr(backup, "_restore_postgres", lambda f, m: {**quiet, "tables": 0})
    monkeypatch.setattr(backup, "_restore_qdrant", lambda f, m: {**quiet, "collections": 0})
    assert backup.restore_check(folder)["passed"]
    kept = folder / "ops" / "llm_hold_releases.jsonl"
    kept.write_text(RELEASE_LINE.replace("0.05", "0.50"), encoding="utf-8")
    result = backup.restore_check(folder)
    assert not result["passed"] and result["files_changed"] == ["ops/llm_hold_releases.jsonl"]
    kept.unlink()  # a copy that is gone is changed too, not a crash
    assert backup.restore_check(folder)["files_changed"] == ["ops/llm_hold_releases.jsonl"]


def test_a_backup_with_no_releases_file_yet_still_passes(
    no_docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # None exists until the first release by hand: named as absent, never an error.
    (no_docker / "llm_calls.jsonl").write_text(CALL_LINE, encoding="utf-8")
    folder = backup.backup("20261202-000000")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert "ops/llm_hold_releases.jsonl" not in manifest["files"]
    assert manifest["ops_absent"] == ["llm_hold_releases.jsonl"]
    quiet = {"problems": []}
    monkeypatch.setattr(backup, "_restore_postgres", lambda f, m: {**quiet, "tables": 0})
    monkeypatch.setattr(backup, "_restore_qdrant", lambda f, m: {**quiet, "collections": 0})
    assert backup.restore_check(folder)["passed"]


def test_a_money_file_is_copied_under_the_call_log_s_lock(
    no_docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A file that changes while it is copied: no line is written while the lock is held, so
    # the copy is whole and its hash names exactly what was copied.
    (no_docker / "llm_calls.jsonl").write_text(CALL_LINE, encoding="utf-8")
    seen: list[str] = []
    real = ledger.locked

    def watched(target: Path) -> Any:
        seen.append(target.name)
        return real(target)

    monkeypatch.setattr(ledger, "locked", watched)
    backup.backup("20261202-000000")
    assert seen and set(seen) == {"llm_calls.jsonl"}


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
