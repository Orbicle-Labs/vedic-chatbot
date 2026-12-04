"""The read functions' shapes and scope rule. No database: an empty list never queries."""

from __future__ import annotations

import pytest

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
