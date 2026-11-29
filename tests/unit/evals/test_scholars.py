"""The scholar pack (task D1.6): the instruction page names every column and every allowed
value of the four sheets, and the pack is written as sheets Excel can read."""

from __future__ import annotations

import csv
from pathlib import Path

from vedic.evals import judge as judging
from vedic.evals import scholars


def page() -> str:
    return scholars.INSTRUCTIONS.read_text(encoding="utf-8")


def test_the_page_names_every_sheet_and_every_column() -> None:
    text = page()
    for name, columns in scholars.SHEETS.items():
        assert f"`{name}`" in text, name
        for column in columns:
            assert f"`{column}`" in text, f"{name}: {column}"


def test_the_page_names_every_value_a_scholar_may_write() -> None:
    text = page()
    values = [
        *scholars.LANGUAGES,
        *scholars.SET_VERDICTS,
        *(v for allowed in judging.MARK_VALUES.values() for v in allowed),
    ]
    for value in values:
        assert f"`{value}`" in text, value


def test_the_answer_review_is_the_judges_marking_sheet() -> None:
    assert scholars.SHEETS["answer_review.csv"] == judging.SHEET_COLUMNS


def test_the_pack_holds_four_empty_sheets_and_the_page(tmp_path: Path) -> None:
    written = scholars.write_pack(tmp_path)
    assert sorted(p.name for p in written) == sorted([*scholars.SHEETS, "INSTRUCTIONS.md"])
    for name, columns in scholars.SHEETS.items():
        path = tmp_path / name
        assert path.read_bytes().startswith(b"\xef\xbb\xbf")  # Excel reads it as UTF-8
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        assert rows == [list(columns)]
    assert (tmp_path / "INSTRUCTIONS.md").read_text(encoding="utf-8") == page()
