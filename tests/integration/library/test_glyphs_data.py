"""D-72 (#237) on the real export: after the build's cleaning, no mantra column holds one of
the 30 known font glyphs, and the plain columns hold no more accent marks of the map than the
society's cells did. Reads the Excel files only, no database. Counts only.

    uv run pytest tests/integration/library/test_glyphs_data.py -m data -s
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from vedic.core.config import get_settings
from vedic.library.excel import list_files, read_sheet
from vedic.library.glyphs import ACCENT_MARKS, GLYPHS
from vedic.library.ingest import mantra_rows
from vedic.library.tables import load_tables

pytestmark = pytest.mark.data

COLUMNS = ("text", "text_accented", "pada", "pada_accented")


@pytest.fixture(scope="module")
def data_dir() -> Path:
    path = get_settings().data_dir
    if not path.is_dir():
        pytest.skip(f"no export at {path}")
    return path


def _accents(text: str | None) -> int:
    return sum(1 for ch in text or "" if ch in ACCENT_MARKS)


def test_no_known_glyph_is_left_and_the_plain_columns_gain_no_accent(data_dir: Path) -> None:
    tables = load_tables()
    names = tables.mantra_columns
    left: Counter[str] = Counter()
    given: Counter[str] = Counter()
    stored: Counter[str] = Counter()
    rows = 0
    for found in list_files(data_dir):
        if found.kind != "mantra":
            continue
        sheet = read_sheet(found.path)
        for sheet_row in sheet.rows:
            given["text"] += _accents(sheet_row.cells[names.text])
            given["pada"] += _accents(sheet_row.cells[names.pada])
        for row in mantra_rows(found.name, sheet, tables):  # type: ignore[arg-type]
            rows += 1
            for column in COLUMNS:
                left.update(f"U+{ord(ch):04X}" for ch in row[column] or "" if ch in GLYPHS)
            stored["text"] += _accents(row["text"])
            stored["pada"] += _accents(row["pada"])
    print(f"\nmantra rows {rows:,}; known glyphs left {dict(left)}")
    print(
        f"accent marks of the map in the plain columns: given {dict(given)}, stored {dict(stored)}"
    )
    assert rows == 20_380
    assert not left
    assert stored == given
