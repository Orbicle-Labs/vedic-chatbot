"""Record text. Tests use invented rows only."""

from __future__ import annotations

import pytest

from vedic.library.records import SECTION_SEPARATOR, record_text
from vedic.library.tables import REF_COLUMN, CellRule, Work

WORK = Work(
    work_id="RiverNotesHindi",
    files=("bhashyas/rigved/RiverNotesHindi.xlsx",),
    veda="rig",
    lang="hi",
    rows=1,
    commentary=("Meaning", "Purport", "Notes"),
    column_lang={"Purport": "en"},
    details=("Metre",),
    excluded={REF_COLUMN: "verse reference or number"},
    cell_rules={"Notes": CellRule(drop_if_matches=r"^seer:", reason="seer lines")},
)


def _cells(**cells: str) -> dict[str, str]:
    row = {
        REF_COLUMN: "1/1/1",
        "Metre": "an invented metre",
        "Meaning": "",
        "Purport": "",
        "Notes": "",
    }
    row.update(cells)
    return row


def test_commentary_cells_join_in_sheet_order_with_a_blank_line() -> None:
    record = record_text(_cells(Meaning="नदी का अर्थ।", Purport="The river.", Notes="A note."), WORK)
    assert record is not None
    assert record.text == SECTION_SEPARATOR.join(["नदी का अर्थ।", "The river.", "A note."])
    assert [s.column for s in record.sections] == ["Meaning", "Purport", "Notes"]


def test_column_names_reference_and_detail_columns_stay_out_of_the_text() -> None:
    record = record_text(_cells(Meaning="only this"), WORK)
    assert record is not None
    assert record.text == "only this"
    assert "Meaning" not in record.text and "1/1/1" not in record.text


def test_each_section_knows_its_position_and_language() -> None:
    record = record_text(_cells(Meaning=" पहला <br> भाग ", Notes="तीसरा"), WORK)
    assert record is not None
    first, second = record.sections
    assert record.text[first.start : first.end] == "पहला\nभाग"
    assert record.text[second.start : second.end] == "तीसरा"
    assert (first.lang, second.lang) == ("hi", "hi")
    english = record_text(_cells(Purport="The hill."), WORK)
    assert english is not None and english.sections[0].lang == "en"


def test_empty_filler_and_ruled_out_cells_add_no_section() -> None:
    record = record_text(_cells(Meaning="missing", Purport="kept", Notes="seer: someone"), WORK)
    assert record is not None
    assert record.text == "kept"
    assert [s.column for s in record.sections] == ["Purport"]


def test_a_row_without_commentary_text_has_no_record_text() -> None:
    assert record_text(_cells(Meaning="N/A", Notes="seer: x"), WORK) is None


def test_a_missing_commentary_column_stops_the_load() -> None:
    row = _cells(Meaning="text")
    del row["Notes"]
    with pytest.raises(KeyError):
        record_text(row, WORK)
