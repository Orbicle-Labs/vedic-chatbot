"""Reading the Excel export. Tests use invented rows only."""

from __future__ import annotations

import datetime
import hashlib
from pathlib import Path

import pytest

from vedic.library.excel import (
    CellValue,
    cell_str,
    dedupe_headers,
    file_sha256,
    list_files,
    sheet_from_rows,
)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, ""),
        (3.0, "3"),
        (1.5, "1.5"),
        (7, "7"),
        (True, "True"),
        ("  word  ", "  word  "),
        (datetime.date(2026, 1, 2), "2026-01-02"),
    ],
)
def test_cells_become_text_and_whole_floats_lose_the_point(value: CellValue, text: str) -> None:
    assert cell_str(value) == text


def test_repeated_and_blank_headers_get_numbered() -> None:
    header = ["Ref", "Notes", " Notes ", "", None, "Notes"]
    assert dedupe_headers(header) == [
        "Ref",
        "Notes",
        "Notes__2",
        "unnamed",
        "unnamed__2",
        "Notes__3",
    ]


def test_rows_keep_the_row_number_excel_shows() -> None:
    raw = [
        ["Mantra Ref ID", "Meaning"],
        ["1/1/1", "first"],
        [None, None],
        ["", "   "],
        ["1/1/2", "second"],
    ]
    sheet = sheet_from_rows(raw)
    assert sheet.header == ("Mantra Ref ID", "Meaning")
    assert [row.excel_row for row in sheet.rows] == [2, 5]
    assert sheet.rows[1].cells == {"Mantra Ref ID": "1/1/2", "Meaning": "second"}
    assert sheet.empty_rows == 2


def test_a_row_holding_only_a_filler_word_is_not_an_empty_row() -> None:
    sheet = sheet_from_rows([["Ref", "Meaning"], [None, "missing"]])
    assert len(sheet.rows) == 1
    assert sheet.empty_rows == 0


def test_short_rows_are_padded_with_empty_cells() -> None:
    sheet = sheet_from_rows([["Ref", "A", "B"], ["2/3"]])
    assert sheet.rows[0].cells == {"Ref": "2/3", "A": "", "B": ""}


def test_the_type_of_the_reference_cell_is_kept() -> None:
    sheet = sheet_from_rows([["Ref", "A"], [1.1, "x"], ["1/2", "y"], [12.0, "z"]])
    assert [row.ref_type for row in sheet.rows] == ["float", "str", "float"]
    assert [row.cells["Ref"] for row in sheet.rows] == ["1.1", "1/2", "12"]


def test_empty_cells_past_the_header_are_ignored() -> None:
    sheet = sheet_from_rows([["Ref", "A"], ["1", "x", None, "  "]])
    assert sheet.rows[0].cells == {"Ref": "1", "A": "x"}


def test_a_filled_cell_past_the_header_stops_the_load() -> None:
    with pytest.raises(ValueError, match="row 3 has 1 filled cells past the header"):
        sheet_from_rows([["Ref", "A"], ["1", "x"], ["2", "y", "lost"]])


@pytest.mark.parametrize("raw", [[], [[None, "  "], ["1", "x"]]])
def test_a_sheet_without_a_header_in_row_one_stops_the_load(raw: list[list[CellValue]]) -> None:
    with pytest.raises(ValueError, match="row 1 is not a header row"):
        sheet_from_rows(raw)


def _touch(root: Path, relative: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def test_files_are_listed_and_an_anthology_in_two_folders_is_one_work(tmp_path: Path) -> None:
    for relative in (
        "samhitas/atharvaveda-samhita.xlsx",
        "samhitas/rigveda-samhita.xlsx",
        "samhitas/samaveda-samhita.xlsx",
        "bhashyas/rigved/SongBookEnglish.xlsx",
        "bhashyas/yajurved/SongBookEnglish.xlsx",
        "bhashyas/samved/RiverNotesHindi.xlsx",
    ):
        _touch(tmp_path, relative)
    files = list_files(tmp_path)
    assert [(f.kind, f.name, f.veda) for f in files] == [
        ("mantra", "rig", "rig"),
        ("mantra", "sama", "sama"),
        ("mantra", "atharva", "atharva"),
        ("work", "RiverNotesHindi", "sama"),
        ("work", "SongBookEnglish", "multi"),
    ]
    assert files[4].copies == (
        "bhashyas/rigved/SongBookEnglish.xlsx",
        "bhashyas/yajurved/SongBookEnglish.xlsx",
    )
    assert files[4].path == tmp_path / "bhashyas/rigved/SongBookEnglish.xlsx"


@pytest.mark.parametrize(
    ("relative", "message"),
    [
        ("samhitas/unknown-samhita.xlsx", "unknown mantra table"),
        ("bhashyas/otherved/Work.xlsx", "unknown Veda folder"),
    ],
)
def test_an_unknown_file_or_folder_stops_the_listing(
    tmp_path: Path, relative: str, message: str
) -> None:
    _touch(tmp_path, relative)
    (tmp_path / "bhashyas").mkdir(exist_ok=True)
    (tmp_path / "samhitas").mkdir(exist_ok=True)
    with pytest.raises(ValueError, match=message):
        list_files(tmp_path)


def test_file_hash_is_the_sha256_of_its_bytes(tmp_path: Path) -> None:
    path = tmp_path / "a.xlsx"
    path.write_bytes(b"invented bytes" * 100_000)
    assert file_sha256(path) == hashlib.sha256(path.read_bytes()).hexdigest()
