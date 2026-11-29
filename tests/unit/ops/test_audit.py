"""The audit writers without a database. Invented text only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vedic.answer.pipeline import AskRecord
from vedic.answer.understand import Turn
from vedic.ops import audit


def test_a_row_the_database_cannot_take_goes_to_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "ask_log.jsonl"
    monkeypatch.setenv("VEDIC_ASK_LOG", str(path))

    def no_database(*args: object, **kwargs: object) -> None:
        raise OSError("invented: no database")

    monkeypatch.setattr(audit, "write_ask", no_database)
    record = AskRecord(request_id="r1", question="An invented question?")
    audit.record_question("r1", "s1", [Turn(question="before", answer="an answer")], record)
    [row] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert (row["request_id"], row["session_id"]) == ("r1", "s1")
    assert row["earlier"] == [{"question": "before", "answer": "an answer"}]
    assert row["record"]["question"] == "An invented question?"


def test_versions_name_the_app_the_commit_and_the_config() -> None:
    found = audit.versions()
    assert set(found) == {"app", "git", "config_sha"}
    assert len(found["config_sha"]) == 16


def test_a_feedback_kind_must_be_known() -> None:
    with pytest.raises(ValueError, match="feedback kind"):
        audit.add_feedback("r1", "angry")
