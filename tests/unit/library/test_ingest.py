"""Building lib rows from sheets. Invented rows and names only."""

from __future__ import annotations

import unicodedata
from typing import Any

import pytest

from vedic.core.ids import content_hash
from vedic.library.excel import CellValue, ExcelFile, Sheet, sheet_from_rows
from vedic.library.ingest import (
    MantraWords,
    Scope,
    check_files,
    display_title,
    issue_rows,
    keep_for_mini,
    mantra_rows,
    mantra_table_issues,
    mantra_words,
    record_rows,
    with_groups,
    work_row,
)
from vedic.library.mantras import mantra_key
from vedic.library.tables import REF_COLUMN, Tables, Work, parse_tables

TEXT, ACC, PADA, PACC = "Text", "Text with accents", "Pada", "Pada with accents"


def _tables(**work_changes: Any) -> Tables:
    table = {"file": "samhitas/x.xlsx", "rows": 0, "details": ["Devata", "Rishi"], "numbers": []}
    work = {
        "files": ["bhashyas/rigved/RiverNotesHindi.xlsx"],
        "veda": "rig",
        "lang": "hi",
        "rows": 0,
        "commentary": ["Meaning", "Purport"],
        "details": ["Metre"],
        "excluded": {REF_COLUMN: "verse reference or number"},
    }
    work.update(work_changes)
    return parse_tables(
        {
            "mantra_columns": {
                "text": TEXT,
                "text_accented": ACC,
                "pada": PADA,
                "pada_accented": PACC,
            },
            "mantra_tables": {v: dict(table) for v in ("rig", "sama", "yajur", "atharva")},
            "works": {"RiverNotesHindi": work},
        }
    )


def _mantra_sheet(*rows: tuple[str, str]) -> Sheet:
    header: list[CellValue] = [REF_COLUMN, TEXT, ACC, PADA, PACC, "Devata", "Rishi"]
    raw: list[list[CellValue]] = [header]
    raw += [[ref, text, text, "p", "p", "an invented deity", ""] for ref, text in rows]
    return sheet_from_rows(raw)


def _work_sheet(*rows: tuple[str, str, str]) -> Sheet:
    header: list[CellValue] = [REF_COLUMN, "Meaning", "Purport", "Metre"]
    return sheet_from_rows([header, *[[ref, a, b, "an invented metre"] for ref, a, b in rows]])


def test_mantra_rows_take_their_id_and_order_from_the_reference() -> None:
    sheet = _mantra_sheet(("1/1/2", "दूसरा"), ("1/1/10", "दसवाँ"), ("1/1/1", "पहला"))
    rows = mantra_rows("rig", sheet, _tables())
    assert [(r["mantra_id"], r["seq"]) for r in rows] == [
        ("rig/1/1/1", 1),
        ("rig/1/1/2", 2),
        ("rig/1/1/10", 3),
    ]
    assert rows[0]["excel_row"] == 4
    assert rows[0]["ref_parts"] == [1, 1, 1]


def test_mantra_rows_clean_their_text_and_map_the_detail_columns() -> None:
    [row] = mantra_rows("rig", _mantra_sheet(("1/1/1", " ऩदी <br> तट ")), _tables())
    assert row["text"] == unicodedata.normalize("NFC", "ऩदी\nतट")
    assert row["deity"] == "an invented deity"
    assert row["seer"] is None  # an empty cell
    assert row["metre"] is None and row["swara"] is None  # not a column of this table
    assert row["text_key"] == unicodedata.normalize("NFC", "ऩदीतट")
    assert row["in_mini"] is False


def test_the_plain_columns_take_the_font_glyphs_without_accents_and_the_accented_with() -> None:
    # D-72: the svarita and a kampa as font glyphs, in the same text for both columns.
    raw: list[list[CellValue]] = [
        [REF_COLUMN, TEXT, ACC, PADA, PACC, "Devata", "Rishi"],
        ["1/1/1", "कख", "कख", "ग", "ग", "", ""],
    ]
    [row] = mantra_rows("atharva", sheet_from_rows(raw), _tables())
    assert row["text"] == "कख१"
    assert row["pada"] == "ग३"
    assert row["text_accented"] == "क᳡ख१॒॑"
    assert row["pada_accented"] == "ग३॒॑"
    assert row["text_key"] == "कख"  # as before the replacement: the key drops digits


def test_an_atharvaveda_paryaya_of_zero_stays_in_the_id() -> None:
    sheet = _mantra_sheet(("1/16/0/3", "क"), ("1/16/0/4", "ख"))
    rows = mantra_rows("atharva", sheet, _tables())
    assert [r["mantra_id"] for r in rows] == ["atharva/1/16/0/3", "atharva/1/16/0/4"]


@pytest.mark.parametrize(
    ("rows", "message"),
    [((("not a ref", "क"),), "no reference"), ((("1/1/1", "क"), ("1/1/1", "ख")), "twice")],
)
def test_a_mantra_table_without_a_clear_reference_stops_the_ingest(
    rows: tuple[tuple[str, str], ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        mantra_rows("rig", _mantra_sheet(*rows), _tables())


def test_a_mantra_shares_the_group_of_the_first_mantra_with_its_text() -> None:
    rig = mantra_rows("rig", _mantra_sheet(("1/1/1", "नदी तट"), ("1/1/2", "वन")), _tables())
    sama = mantra_rows("sama", _mantra_sheet(("5", "नदी । तट ॥१॥"), ("6", "पर्वत")), _tables())
    atharva = mantra_rows("atharva", _mantra_sheet(("1/1/1", "वन")), _tables())
    groups = {r["mantra_id"]: r["group_id"] for r in with_groups([*atharva, *sama, *rig])}
    assert groups == {
        "rig/1/1/1": "rig/1/1/1",
        "rig/1/1/2": "rig/1/1/2",
        "sama/5": "rig/1/1/1",
        "sama/6": "sama/6",
        "atharva/1/1/1": "rig/1/1/2",
    }


def test_a_mantra_with_empty_text_is_its_own_group() -> None:
    rows = mantra_rows("rig", _mantra_sheet(("1/1/1", ""), ("1/1/2", "")), _tables())
    assert [r["group_id"] for r in with_groups(rows)] == ["rig/1/1/1", "rig/1/1/2"]


def test_a_work_row_takes_its_title_status_and_search_flag_from_the_map() -> None:
    work = _tables().works["RiverNotesHindi"]
    sheet = _work_sheet(("1/1/1", "अर्थ", ""))
    scope = Scope(frozenset({"hi", "sa", "en"}), frozenset())
    row = work_row(work, sheet, "0" * 64, scope)
    assert row["display_title"] == "River Notes Hindi"
    assert (row["status"], row["searched"], row["data_rows"]) == ("pending", True, 1)
    left_out = work_row(
        work, sheet, "0" * 64, Scope(scope.searched_languages, frozenset({work.work_id}))
    )
    assert (left_out["status"], left_out["searched"]) == ("excluded", False)
    assert (
        work_row(work, sheet, "0" * 64, Scope(frozenset({"en"}), frozenset()))["searched"] is False
    )


def test_display_titles_split_the_file_name_at_capitals() -> None:
    assert display_title("RigvedaBhashyaInventedNameHindi") == "Rigveda Bhashya Invented Name Hindi"


def _records(work: Work, *rows: tuple[str, str, str], mantras: set[str]) -> list[dict[str, Any]]:
    return record_rows(work, _work_sheet(*rows), mantras)


def test_a_record_names_its_work_mantra_and_occurrence() -> None:
    work = _tables().works["RiverNotesHindi"]
    rows = _records(work, ("1/1/1", "अर्थ", "भाव"), mantras={"rig/1/1/1"})
    [row] = rows
    assert row["record_id"] == "RiverNotesHindi|rig/1/1/1|1"
    assert (row["mantra_id"], row["occurrence"], row["flags"]) == ("rig/1/1/1", 1, [])
    assert row["text"] == "अर्थ\n\nभाव"
    assert row["text_hash"] == content_hash("अर्थ\n\nभाव")
    assert row["details"] == {"Metre": "an invented metre"}
    assert row["ref_cell"] == "1/1/1"


def test_a_repeated_reference_gets_the_next_occurrence_and_a_flag() -> None:
    work = _tables().works["RiverNotesHindi"]
    rows = _records(work, ("1/1/1", "क", ""), ("1/1/1", "ख", ""), mantras={"rig/1/1/1"})
    assert [r["record_id"] for r in rows] == [
        "RiverNotesHindi|rig/1/1/1|1",
        "RiverNotesHindi|rig/1/1/1|2",
    ]
    assert rows[1]["flags"] == ["repeated_reference"]


@pytest.mark.parametrize("ref", ["not a reference", "9/9/9", "1/1"])
def test_a_row_that_names_no_single_mantra_keeps_its_excel_row_as_id(ref: str) -> None:
    work = _tables().works["RiverNotesHindi"]
    [row] = _records(work, (ref, "क", ""), mantras={"rig/1/1/1"})
    assert row["record_id"] == "RiverNotesHindi|row/2|1"
    assert row["mantra_id"] is None
    assert row["flags"] == ["no_single_mantra"]


def test_an_anthology_row_resolves_only_when_one_veda_has_the_mantra() -> None:
    work = _tables(veda="multi").works["RiverNotesHindi"]
    mantras = {"rig/1/1/1", "atharva/1/1/1", "rig/2/2/2", "atharva/3/3/3/3", "yajur/4/4"}
    rows = _records(
        work,
        ("1/1/1", "क", ""),
        ("2/2/2", "ख", ""),
        ("3/3/3/3", "ग", ""),
        ("4/4", "घ", ""),
        mantras=mantras,
    )
    assert [r["mantra_id"] for r in rows] == [None, "rig/2/2/2", "atharva/3/3/3/3", "yajur/4/4"]


def test_a_row_of_only_filler_is_stored_with_no_text_and_a_flag() -> None:
    work = _tables().works["RiverNotesHindi"]
    [filler, empty] = _records(
        work, ("1/1/1", "missing", "N/A"), ("1/1/2", "", ""), mantras={"rig/1/1/1", "rig/1/1/2"}
    )
    assert (filler["text"], filler["flags"]) == ("", ["filler_only"])
    assert (empty["text"], empty["flags"]) == ("", [])


def test_the_export_must_hold_exactly_the_files_of_the_map() -> None:
    tables = _tables()
    mantra = [
        ExcelFile("mantra", v, v, None, (f"samhitas/{v}.xlsx",))
        for v in ("rig", "sama", "yajur", "atharva")
    ]  # type: ignore[arg-type]
    good = ExcelFile(
        "work", "RiverNotesHindi", "rig", None, ("bhashyas/rigved/RiverNotesHindi.xlsx",)
    )  # type: ignore[arg-type]
    check_files([*mantra, good], tables)
    stray = ExcelFile(
        "work", "OtherWorkHindi", "rig", None, ("bhashyas/rigved/OtherWorkHindi.xlsx",)
    )  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="OtherWorkHindi"):
        check_files([*mantra, good, stray], tables)
    with pytest.raises(ValueError, match="mantra tables"):
        check_files([good], tables)


def test_a_work_row_carries_its_twin_and_series() -> None:
    work = _tables(twin=None, series="river", series_order=1).works["RiverNotesHindi"]
    row = work_row(
        work, _work_sheet(("1/1/1", "क", "")), "0" * 64, Scope(frozenset({"hi"}), frozenset())
    )
    assert (row["twin_work_id"], row["series_id"], row["series_order"]) == (None, "river", 1)


def _issues(
    work: Work, rows: list[tuple[str, str, str]], mantras: set[str]
) -> list[dict[str, Any]]:
    sheet = _work_sheet(*rows)
    return issue_rows(work, sheet, record_rows(work, sheet, mantras), mantras)


def test_issues_follow_c2s_rules_for_references() -> None:
    work = _tables().works["RiverNotesHindi"]
    rows = [("not a ref", "क", ""), ("9/9/9", "ख", ""), ("1/1/1", "ग", ""), ("1/1/1", "घ", "")]
    found = sorted((i["kind"], i["excel_row"]) for i in _issues(work, rows, {"rig/1/1/1"}))
    assert found == [
        ("duplicate_reference_in_work", 4),
        ("duplicate_reference_in_work", 5),
        ("unreadable_reference", 2),
        ("verse_missing", 3),
    ]


def test_an_anthology_row_in_two_vedas_is_an_unclear_veda_issue() -> None:
    work = _tables(veda="multi").works["RiverNotesHindi"]
    [issue] = _issues(work, [("1/1/1", "क", "")], {"rig/1/1/1", "atharva/1/1/1"})
    assert issue["kind"] == "unclear_veda"
    assert issue["record_id"] == "RiverNotesHindi|row/2|1"
    assert "rig and atharva" in issue["detail"]


def test_a_cell_of_excels_maximum_length_is_an_issue() -> None:
    work = _tables().works["RiverNotesHindi"]
    [issue] = _issues(work, [("1/1/1", "क" * 32_767, "")], {"rig/1/1/1"})
    assert (issue["kind"], issue["column_name"]) == ("cell_cut_at_32767", "Meaning")


def test_a_filler_only_row_is_an_issue_with_no_column() -> None:
    work = _tables().works["RiverNotesHindi"]
    [issue] = _issues(work, [("1/1/1", "missing", "")], {"rig/1/1/1"})
    assert (issue["kind"], issue["column_name"]) == ("filler_only", None)
    assert issue["record_id"] == "RiverNotesHindi|rig/1/1/1|1"


def test_a_clean_row_has_no_issue() -> None:
    work = _tables().works["RiverNotesHindi"]
    assert _issues(work, [("1/1/1", "क", "ख")], {"rig/1/1/1"}) == []


def test_the_two_yajurveda_rows_that_c2_flagged_are_mantra_table_issues() -> None:
    sheet = _mantra_sheet(("25/46", "क"), ("25/47", "ख"), ("25/48", "ग"))
    found = mantra_table_issues("yajur", sheet, _tables())
    assert [(i["kind"], i["mantra_table"], i["work_id"], i["excel_row"]) for i in found] == [
        ("yajurveda_extra_row", "yajur", None, 3),
        ("yajurveda_extra_row", "yajur", None, 4),
    ]
    assert mantra_table_issues("rig", sheet, _tables()) == []


def test_the_mini_library_keeps_listed_mantras_in_searched_works_only() -> None:
    mini = frozenset({"rig/1/1/1"})
    searched, unsearched = {"searched": True}, {"searched": False}
    assert keep_for_mini({"mantra_id": "rig/1/1/1"}, searched, mini)
    assert not keep_for_mini({"mantra_id": "rig/1/1/2"}, searched, mini)
    assert not keep_for_mini({"mantra_id": "rig/1/1/1"}, unsearched, mini)
    assert not keep_for_mini({"mantra_id": None}, searched, mini)


# A3.2 (D-70): an anthology row whose reference exists in two Vedas, named by its own text.
RIG_TEXT = "कलमः वनधरः पुनरगमत् टठडः"
ATHARVA_TEXT = "कलमः सुधरः मेघपतिः तरुणः"
TWO = {"rig/1/1/1", "atharva/1/1/1"}


def _two_mantras() -> dict[str, MantraWords]:
    return mantra_words(
        [
            {
                "mantra_id": "rig/1/1/1",
                "text": RIG_TEXT,
                "pada": "कलमः । वनधरः । पुनः । अगमत् । टठडः ॥",
                "text_key": mantra_key(RIG_TEXT),
            },
            {
                "mantra_id": "atharva/1/1/1",
                "text": ATHARVA_TEXT,
                "pada": "कलमः । सुधरः । मेघपतिः । तरुणः ॥",
                "text_key": mantra_key(ATHARVA_TEXT),
            },
        ]
    )


def _anthology(*rows: tuple[str, str, str]) -> list[dict[str, Any]]:
    work = _tables(veda="multi").works["RiverNotesHindi"]
    return record_rows(work, _work_sheet(*rows), TWO, _two_mantras())


def test_an_anthology_row_that_quotes_one_mantra_whole_gets_it_and_keeps_its_row_id() -> None:
    [row] = _anthology(("1/1/1", f"मन्त्रः {RIG_TEXT} इति", "अर्थ"))
    assert (row["mantra_id"], row["record_id"], row["occurrence"]) == (
        "rig/1/1/1",
        "RiverNotesHindi|row/2|1",
        1,
    )
    assert row["flags"] == []


def test_three_words_that_only_one_mantra_has_name_it() -> None:
    [row] = _anthology(
        ("1/1/1", "सुधरः मेघपतिः तरुणः का अर्थ", "कलमः")
    )  # the shared word counts for neither
    assert row["mantra_id"] == "atharva/1/1/1"


@pytest.mark.parametrize(
    "meaning",
    [
        "सुधरः मेघपतिः का अर्थ",  # two words only
        "वनधरः सुधरः मेघपतिः तरुणः",  # words that only one has, of both
        f"{RIG_TEXT} {ATHARVA_TEXT}",  # both quoted whole
        "कोई शब्द नहीं",  # no word of either
    ],
)
def test_a_row_whose_text_names_neither_alone_stays_without_a_mantra(meaning: str) -> None:
    [row] = _anthology(("1/1/1", meaning, ""))
    assert (row["mantra_id"], row["flags"]) == (None, ["no_single_mantra"])


def test_two_rows_named_by_text_for_one_mantra_count_their_occurrence() -> None:
    rows = _anthology(("1/1/1", RIG_TEXT, ""), ("1/1/1", RIG_TEXT, ""))
    assert [(r["record_id"], r["occurrence"], r["flags"]) for r in rows] == [
        ("RiverNotesHindi|row/2|1", 1, []),
        ("RiverNotesHindi|row/3|1", 2, ["repeated_reference"]),
    ]


def test_without_the_mantras_words_an_anthology_row_stays_without_a_mantra() -> None:
    work = _tables(veda="multi").works["RiverNotesHindi"]
    [row] = record_rows(work, _work_sheet(("1/1/1", RIG_TEXT, "")), TWO)
    assert row["mantra_id"] is None


def test_an_anthology_row_named_by_its_text_stays_an_issue_that_says_so() -> None:
    work = _tables(veda="multi").works["RiverNotesHindi"]
    sheet = _work_sheet(("1/1/1", RIG_TEXT, ""))
    [issue] = issue_rows(work, sheet, record_rows(work, sheet, TWO, _two_mantras()), TWO)
    assert issue["kind"] == "unclear_veda"
    assert issue["record_id"] == "RiverNotesHindi|row/2|1"
    assert issue["detail"].endswith("the row's own text names rig/1/1/1 (D-70)")
