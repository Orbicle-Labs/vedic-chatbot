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
    }


def test_index_rows_add_the_veda_to_passage_rows() -> None:
    fields = set(lib_read.IndexPassageRow.model_fields) - set(lib_read.PassageRow.model_fields)
    assert fields == {"veda"}
