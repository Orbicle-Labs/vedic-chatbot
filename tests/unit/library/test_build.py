"""Spreadsheet rows to library rows. Sheets and text are invented."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from vedic.library.build import (
    UnknownColumnsError,
    WorkSource,
    assign_same_text_groups,
    column_plan,
    discover_works,
    mantras_from_sheet,
    records_from_sheet,
)
from vedic.library.config import LibraryConfig, load_library_config
from vedic.library.excel import Sheet, dedupe_headers
from vedic.library.refs import norm_ref, vedas_for_shape

CONFIG: dict[str, Any] = {
    "samhitas": {
        "files": {veda: f"samhitas/{veda}.xlsx" for veda in ("rig", "sama", "yajur", "atharva")},
        "columns": {
            "ref": "Ref",
            "text": "Text",
            "text_accented": "Accented",
            "pada": "Pada",
            "pada_accented": "Pada accented",
            "devata": "Devata",
            "rishi": "Rishi",
            "chhanda": "Chhanda",
            "swara": "Swara",
        },
    },
    "commentary": {
        "folders": {"rigved": "rig", "atharvaved": "atharva"},
        "ref_column": "Ref",
        "language_suffixes": {"Hindi": "hi", "English": "en", "fromBengali": "bn"},
    },
    "column_roles": {
        "subject": ["Topic"],
        "purport": ["Gist"],
        "notes": ["Remarks"],
        "skip": ["Verse"],
    },
    "column_overrides": {"WorkHindi": {"Remarks": {"lang": "sa"}}},
    "cell_rules": {"WorkHindi": {"Remarks": {"drop_if_matches": "^SEER:", "why": "test"}}},
}


@pytest.fixture
def config() -> LibraryConfig:
    return LibraryConfig.model_validate(CONFIG)


def _sheet(header: list[str], rows: list[list[Any]]) -> Sheet:
    return Sheet(path=Path("invented.xlsx"), header=header, rows=rows)


def test_references_are_normalised() -> None:
    assert norm_ref(" 01 / 2 / 3 ") == "1/2/3"
    assert norm_ref("1/2/3॥3॥") == "1/2/3"
    assert norm_ref("chapter one") == ""
    assert vedas_for_shape("1/2/3") == ["rig", "atharva"]
    assert vedas_for_shape("5") == ["sama"]


def test_repeated_headers_get_a_suffix() -> None:
    assert dedupe_headers(["Gist", "Gist", None, "Gist"]) == [
        "Gist",
        "Gist__2",
        "unnamed",
        "Gist__3",
    ]


def test_mantra_rows_and_bad_references(config: LibraryConfig) -> None:
    sheet = _sheet(
        ["Ref", "Text", "Devata"],
        [["1/1/1", "प्रथम मन्त्र", "देव"], ["not a ref", "x", None], ["1/1", "short ref", None]],
    )
    mantras, issues = mantras_from_sheet("rig", sheet, config, "samhitas/rig.xlsx")
    assert [m.mantra_id for m in mantras] == ["rig/1/1/1"]
    assert mantras[0].sort_key == (0, 1, 1, 1)
    assert mantras[0].devata == "देव" and mantras[0].pada is None
    assert [(issue.kind, issue.source_row) for issue in issues] == [("bad_ref", 3), ("bad_ref", 4)]


def test_mantras_with_the_same_text_share_the_first_ones_group(config: LibraryConfig) -> None:
    rig, _ = mantras_from_sheet(
        "rig", _sheet(["Ref", "Text"], [["1/1/1", "समान पाठ"]]), config, "r"
    )
    sama, _ = mantras_from_sheet("sama", _sheet(["Ref", "Text"], [["7", "समान पाठ।"]]), config, "s")
    grouped = {m.mantra_id: m.same_text_group for m in assign_same_text_groups(sama + rig)}
    assert grouped == {"rig/1/1/1": "rig/1/1/1", "sama/7": "rig/1/1/1"}


def test_an_unknown_header_stops_the_build(config: LibraryConfig) -> None:
    with pytest.raises(UnknownColumnsError, match="Surprise"):
        column_plan("WorkHindi", ["Ref", "Topic", "Surprise"], config, "hi")


def test_columns_get_roles_languages_and_skips(config: LibraryConfig) -> None:
    plan = column_plan("WorkHindi", ["Ref", "Verse", "Topic", "Remarks", "Topic__2"], config, "hi")
    assert [(c.header, c.role, c.lang) for c in plan] == [
        ("Topic", "subject", "hi"),
        ("Remarks", "notes", "sa"),
        ("Topic", "subject", "hi"),
    ]
    assert plan[1].drop_cell is not None


def _records(
    config: LibraryConfig, rows: list[list[Any]], vedas: tuple[str, ...] = ("rig",)
) -> Any:
    source = WorkSource("WorkHindi", tuple(f"bhashyas/{v}/WorkHindi.xlsx" for v in vedas), vedas)
    return records_from_sheet(
        source,
        _sheet(["Ref", "Topic", "Gist", "Remarks"], rows),
        config=config,
        mantra_refs={"rig": {"1/1/1", "1/1/2"}, "atharva": {"1/1/1", "2/2/2"}},
        work_lang="hi",
        searched=True,
    )


def test_each_row_becomes_one_record_with_its_fields(config: LibraryConfig) -> None:
    result = _records(config, [["1/1/1", "विषय", "सार", "N/A"]])
    [record] = result.records
    assert record.record_id == "WorkHindi|rig/1/1/1|1"
    assert record.char_count == len("विषय") + len("सार")
    assert [(f.field_no, f.role, f.text) for f in result.fields] == [
        (1, "subject", "विषय"),
        (2, "purport", "सार"),
    ]
    assert result.work.records == 1 and result.work.searched


def test_rows_that_cannot_be_placed_become_issues(config: LibraryConfig) -> None:
    result = _records(
        config,
        [
            ["", "a", None, None],  # no reference
            ["9/9/9", "a", None, None],  # no such mantra
            ["1/1/2", None, "-", None],  # empty
            ["1/1/2", "SEER: x", None, "SEER: dropped"],  # Remarks cell matches the drop rule
        ],
    )
    kinds = [issue.kind for issue in result.issues]
    assert kinds == ["bad_ref", "unknown_ref", "empty_row", "dropped_cell"]
    assert [r.mantra_id for r in result.records] == ["rig/1/1/2"]


def test_an_exact_repeat_is_dropped_and_a_different_one_is_kept(config: LibraryConfig) -> None:
    result = _records(
        config,
        [["1/1/1", "एक", None, None], ["1/1/1", "एक", None, None], ["1/1/1", "दो", None, None]],
    )
    assert [r.record_id for r in result.records] == [
        "WorkHindi|rig/1/1/1|1",
        "WorkHindi|rig/1/1/1|2",
    ]
    assert [issue.kind for issue in result.issues] == ["duplicate_row"]


def test_an_anthology_row_takes_the_veda_its_reference_fits(config: LibraryConfig) -> None:
    result = _records(
        config, [["2/2/2", "a", None, None], ["1/1/1", "b", None, None]], vedas=("rig", "atharva")
    )
    assert [r.mantra_id for r in result.records] == ["atharva/2/2/2"]
    assert [(i.kind, i.detail) for i in result.issues] == [
        ("ambiguous_ref", "fits rig and atharva")
    ]


def test_works_in_several_folders_are_one_anthology(tmp_path: Path, config: LibraryConfig) -> None:
    for folder, name in (
        ("rigved", "OneHindi"),
        ("rigved", "BothEnglish"),
        ("atharvaved", "BothEnglish"),
    ):
        (tmp_path / "bhashyas" / folder).mkdir(parents=True, exist_ok=True)
        (tmp_path / "bhashyas" / folder / f"{name}.xlsx").write_bytes(b"")
    works = {work.work_id: work for work in discover_works(tmp_path, config)}
    assert works["BothEnglish"].vedas == ("rig", "atharva") and works["BothEnglish"].is_anthology
    assert not works["OneHindi"].is_anthology


def test_the_language_comes_from_the_end_of_the_file_name(config: LibraryConfig) -> None:
    assert config.language_of("SomeWorkHindi") == "hi"
    assert config.language_of("TranslatedfromBengali") == "bn"
    assert config.language_of("SomeWorkHindi (2)") == "hi"
    assert config.language_of("Mystery") is None


def test_the_repo_library_config_is_valid() -> None:
    config = load_library_config()
    assert config.role_by_header  # every header maps to exactly one role
    assert config.language_of("AnyWorkSanskrit") == "sa"
