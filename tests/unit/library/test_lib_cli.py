"""`vedic lib` stops on a database error without printing the rows it tried to write (X on
#103). Invented text, no database."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from typer.testing import CliRunner

from vedic.library import cli


class _Diag:
    constraint_name = "pk_word_meanings"


class _UniqueViolation(Exception):
    diag = _Diag()


def test_a_database_error_names_its_kind_and_constraint_but_no_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused(engine: object) -> None:
        raise IntegrityError(
            "INSERT INTO kb.word_meanings ...",
            {"word": "कखगा", "record_id": "RiverNotesHindi|rig/1/1/1|1"},
            _UniqueViolation("duplicate key value: (कखगा)"),
        )

    monkeypatch.setattr(cli, "run_meanings", refused)
    monkeypatch.setattr(cli, "get_engine", lambda: None)
    result = CliRunner().invoke(cli.app, ["meanings"])
    assert result.exit_code == 1
    assert "Refused by the database: _UniqueViolation on pk_word_meanings" in result.output
    assert "कखगा" not in result.output and "RiverNotesHindi" not in result.output
