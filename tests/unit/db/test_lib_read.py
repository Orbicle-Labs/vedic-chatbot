"""The read functions' shapes and scope rule. No database: an empty list never queries, and the
word-meaning read runs on a fake engine with invented rows."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, NamedTuple

import pytest
from sqlalchemy.dialects import postgresql

from vedic.db import lib_read


def test_an_empty_list_of_ids_gives_an_empty_answer_without_a_query() -> None:
    assert lib_read.works_by_ids([]) == {}
    assert lib_read.mantras_by_ids([]) == {}
    assert lib_read.passages_by_ids([]) == {}
    assert lib_read.searched_passages_for_mantras([]) == []


def test_only_mini_and_full_are_scopes() -> None:
    with pytest.raises(ValueError, match="scope"):
        lib_read._in_scope("half")  # type: ignore[arg-type]


def test_work_names_carry_the_field_names_the_answer_pipeline_uses() -> None:
    row = lib_read.WorkNamesRow(work_id="RiverNotesHindi", title="River Notes Hindi")
    assert row.model_dump() == {
        "work_id": "RiverNotesHindi",
        "title": "River Notes Hindi",
        "author": None,
        "twin": None,
    }


def test_a_twin_is_found_either_way_round() -> None:
    twins = lib_read._twins([("RiverNotesSanskrit", "RiverNotesHindi")])
    assert twins == {
        "RiverNotesSanskrit": "RiverNotesHindi",
        "RiverNotesHindi": "RiverNotesSanskrit",
    }


def test_a_work_with_no_pair_has_no_twin() -> None:
    twins = lib_read._twins([("RiverNotesSanskrit", "RiverNotesHindi")])
    assert "HillSongsHindi" not in twins
    assert lib_read._twins([]) == {}


def test_a_works_own_pointer_wins_and_otherwise_the_first_pair_given() -> None:
    twins = lib_read._twins(
        [("HillSongsSanskrit", "HillSongsHindi"), ("LakeSongsSanskrit", "HillSongsHindi")]
    )
    assert twins["HillSongsHindi"] == "HillSongsSanskrit"
    assert twins["LakeSongsSanskrit"] == "HillSongsHindi"


def test_index_rows_add_the_veda_to_passage_rows() -> None:
    fields = set(lib_read.IndexPassageRow.model_fields) - set(lib_read.PassageRow.model_fields)
    assert fields == {"veda"}


class _Found(NamedTuple):
    passage_id: str
    record_id: str
    mantra_id: str
    work_id: str
    lang: str
    sections: list[str]
    text: str
    ordinal: int


class _Engine:
    """Answers every query with the given rows and keeps each statement it was asked."""

    def __init__(self, rows: list[_Found]) -> None:
        self.rows = rows
        self.asked: list[Any] = []

    @contextmanager
    def connect(self) -> Iterator[_Engine]:
        yield self

    def execute(self, stmt: Any) -> Any:
        self.asked.append(stmt)
        return SimpleNamespace(all=lambda: self.rows)


def _found(work: str, mantra: str, ordinal: int) -> _Found:
    return _Found(
        passage_id=f"{work}-{mantra}-{ordinal}",
        record_id=f"{work}|{mantra}|1",
        mantra_id=mantra,
        work_id=work,
        lang="hi",
        sections=["meaning"],
        text="An invented passage.",
        ordinal=ordinal,
    )


def _word_meaning_passages(key: str, mantras: list[str], engine: _Engine, **scope: Any) -> Any:
    return lib_read.word_meaning_passages(key, mantras, engine=engine, **scope)  # type: ignore[arg-type]


def test_a_word_meaning_read_with_no_key_or_no_mantras_makes_no_query() -> None:
    engine = _Engine([])
    assert _word_meaning_passages("", ["rig/1/1/1"], engine) == []
    assert _word_meaning_passages("riverword", [], engine) == []
    assert engine.asked == []


def test_a_word_meaning_read_refuses_a_wrong_scope_before_any_query() -> None:
    engine = _Engine([])
    with pytest.raises(ValueError, match="scope"):
        _word_meaning_passages("riverword", ["rig/1/1/1"], engine, scope="half")
    assert engine.asked == []


def test_word_meaning_passages_come_in_the_order_of_the_mantras_then_record_and_passage() -> None:
    engine = _Engine(
        [
            _found("RiverNotesHindi", "rig/1/1/1", 1),
            _found("RiverNotesHindi", "rig/1/1/2", 2),
            _found("HillSongsHindi", "rig/1/1/2", 1),
            _found("RiverNotesHindi", "rig/1/1/2", 1),
        ]
    )
    found = _word_meaning_passages("riverword", ["rig/1/1/2", "rig/1/1/1", "rig/1/1/2"], engine)
    assert [row.passage_id for row in found] == [
        "HillSongsHindi-rig/1/1/2-1",
        "RiverNotesHindi-rig/1/1/2-1",
        "RiverNotesHindi-rig/1/1/2-2",
        "RiverNotesHindi-rig/1/1/1-1",
    ]
    assert all(isinstance(row, lib_read.PassageRow) for row in found)


def test_a_word_meaning_passage_holds_an_entry_of_exactly_the_key_in_its_span() -> None:
    engine = _Engine([])
    _word_meaning_passages("riverword", ["rig/1/1/1"], engine, scope="mini")
    (stmt,) = engine.asked
    sql = " ".join(
        str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
        .lower()
        .split()
    )
    assert "exists (select * from kb.word_meanings" in sql
    assert "kb.word_meanings.record_id = lib.passages.record_id" in sql
    assert "kb.word_meanings.search_key = 'riverword'" in sql
    assert "kb.word_meanings.word_start >= lib.passages.start_pos" in sql
    assert "kb.word_meanings.word_start < lib.passages.end_pos" in sql
    assert "lib.passages.searched" in sql and "lib.mantras.in_mini is true" in sql
