"""The column map. The real config/tables.yaml holds column names only, no library text."""

from __future__ import annotations

import copy
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from vedic.core.ids import VEDAS
from vedic.library.tables import REF_COLUMN, Veda, load_tables, parse_tables


def _raw() -> dict[str, Any]:
    """A small valid column map with invented names."""
    table = {"file": "samhitas/x.xlsx", "rows": 3, "details": ["Seer"], "numbers": [REF_COLUMN]}
    return {
        "mantra_columns": {
            "text": "Text",
            "text_accented": "Text with accents",
            "pada": "Pada",
            "pada_accented": "Pada with accents",
        },
        "mantra_tables": {veda: dict(table) for veda in VEDAS},
        "works": {
            "RiverNotesHindi": {
                "files": ["bhashyas/rigved/RiverNotesHindi.xlsx"],
                "veda": "rig",
                "lang": "hi",
                "rows": 2,
                "commentary": ["Meaning", "Purport"],
                "column_lang": {"Purport": "en"},
                "details": ["Metre"],
                "excluded": {REF_COLUMN: "verse reference or number", "Notes": "cross-references"},
                "cell_rules": {"Meaning": {"drop_if_matches": "^seer:", "reason": "seer lines"}},
            },
            "SpareBookEnglish": {
                "files": ["bhashyas/samved/SpareBookEnglish.xlsx"],
                "veda": "sama",
                "lang": "en",
                "rows": 1,
                "commentary": [],
                "excluded": {REF_COLUMN: "test data", "Body": "test data"},
                "exclude_reason": "test data only",
            },
        },
    }


def test_a_valid_column_map_loads_and_each_work_knows_its_id() -> None:
    tables = parse_tables(_raw())
    work = tables.works["RiverNotesHindi"]
    assert work.work_id == "RiverNotesHindi"
    assert work.commentary == ("Meaning", "Purport")
    assert tables.mantra_tables["sama"].details == ("Seer",)


def test_each_column_has_one_role_and_unknown_columns_have_none() -> None:
    work = parse_tables(_raw()).works["RiverNotesHindi"]
    assert work.role("Meaning") == "commentary"
    assert work.role("Metre") == "details"
    assert work.role(REF_COLUMN) == "excluded"
    assert work.role("Never seen") is None
    assert work.columns() == {"Meaning", "Purport", "Metre", REF_COLUMN, "Notes"}


def test_a_column_takes_the_works_language_unless_the_map_says_otherwise() -> None:
    work = parse_tables(_raw()).works["RiverNotesHindi"]
    assert work.language_of("Meaning") == "hi"
    assert work.language_of("Purport") == "en"


def test_a_cell_rule_drops_only_matching_cells() -> None:
    rule = parse_tables(_raw()).works["RiverNotesHindi"].cell_rules["Meaning"]
    assert rule.drops("seer: someone")
    assert not rule.drops("the seer said")


def _broken(change: str) -> dict[str, Any]:
    raw = copy.deepcopy(_raw())
    work = raw["works"]["RiverNotesHindi"]
    match change:
        case "two roles":
            work["details"] = ["Meaning"]
        case "no reference column":
            del work["excluded"][REF_COLUMN]
        case "no commentary":
            work["commentary"] = []
            del work["column_lang"]
            del work["cell_rules"]
        case "language of a non-commentary column":
            work["column_lang"] = {"Notes": "sa"}
        case "rule on a non-commentary column":
            work["cell_rules"] = {"Notes": {"drop_if_matches": "x", "reason": "r"}}
        case "bad pattern":
            work["cell_rules"]["Meaning"]["drop_if_matches"] = "(unclosed"
        case "file of another work":
            work["files"] = ["bhashyas/rigved/OtherWork.xlsx"]
        case "unknown veda":
            work["veda"] = "fifth"
        case "missing mantra table":
            del raw["mantra_tables"]["atharva"]
        case "unknown key":
            work["colour"] = "blue"
    return raw


@pytest.mark.parametrize(
    "change",
    [
        "two roles",
        "no reference column",
        "no commentary",
        "language of a non-commentary column",
        "rule on a non-commentary column",
        "bad pattern",
        "file of another work",
        "unknown veda",
        "missing mantra table",
        "unknown key",
    ],
)
def test_a_broken_column_map_is_refused(change: str) -> None:
    with pytest.raises((ValidationError, ValueError)):
        parse_tables(_broken(change))


def _with_sanskrit_twin(twin: str) -> dict[str, Any]:
    raw = copy.deepcopy(_raw())
    raw["works"]["RiverNotesSanskrit"] = {
        "files": ["bhashyas/rigved/RiverNotesSanskrit.xlsx"],
        "veda": "rig",
        "lang": "sa",
        "rows": 1,
        "commentary": ["Meaning"],
        "excluded": {REF_COLUMN: "verse reference or number"},
        "twin": twin,
    }
    return raw


def test_a_sanskrit_work_points_to_its_hindi_twin_which_loads_first() -> None:
    tables = parse_tables(_with_sanskrit_twin("RiverNotesHindi"))
    assert tables.works["RiverNotesSanskrit"].twin == "RiverNotesHindi"
    order = [work.work_id for work in tables.works_in_load_order()]
    assert order.index("RiverNotesHindi") < order.index("RiverNotesSanskrit")


@pytest.mark.parametrize("twin", ["NoSuchWorkHindi", "SpareBookEnglish", "RiverNotesSanskrit"])
def test_a_twin_must_be_another_hindi_work(twin: str) -> None:
    with pytest.raises((ValidationError, ValueError)):
        parse_tables(_with_sanskrit_twin(twin))


def test_a_series_counts_its_places_once_each() -> None:
    raw = copy.deepcopy(_raw())
    raw["works"]["RiverNotesHindi"].update(series="river", series_order=1)
    raw["works"]["SpareBookEnglish"].update(series="river", series_order=2)
    assert parse_tables(raw).works["SpareBookEnglish"].series_order == 2
    raw["works"]["SpareBookEnglish"]["series_order"] = 3
    with pytest.raises((ValidationError, ValueError)):
        parse_tables(raw)
    del raw["works"]["SpareBookEnglish"]["series_order"]
    with pytest.raises((ValidationError, ValueError)):
        parse_tables(raw)


def test_the_real_column_map_has_nine_twins_and_one_series_of_five() -> None:
    works = load_tables().works.values()
    twins = [work for work in works if work.twin]
    assert len(twins) == 9 and all(work.lang == "sa" for work in twins)
    series = sorted((w.series_order, w.lang, w.veda) for w in works if w.series)
    assert series == [(n, "hi", "rig") for n in range(1, 6)]


def test_the_veda_names_agree_with_the_ids_module() -> None:
    assert set(get_args(Veda)) == set(VEDAS)


def test_the_real_column_map_loads() -> None:
    tables = load_tables()
    assert set(tables.mantra_tables) == set(VEDAS)
    assert len(tables.works) == 107
    assert sum(work.veda == "multi" for work in tables.works.values()) == 20
    assert sum(len(work.files) for work in tables.works.values()) == 151
    left_out = [work for work in tables.works.values() if work.exclude_reason]
    assert len(left_out) == 1
    assert not left_out[0].commentary


def test_the_mini_library_lists_each_mantra_id_once() -> None:
    raw = copy.deepcopy(_raw())
    raw["mini_library"] = ["rig/1/1/1", "atharva/1/16/0/3"]
    assert parse_tables(raw).mini_library == ("rig/1/1/1", "atharva/1/16/0/3")
    for bad in (["rig/1/1/1", "rig/1/1/1"], ["rig/1/1"], ["moon/1"]):
        raw["mini_library"] = bad
        with pytest.raises((ValidationError, ValueError)):
            parse_tables(raw)
