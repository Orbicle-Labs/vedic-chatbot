"""A3.2 (D-70) on the real export: the anthology rows whose reference exists in two Vedas, and
how many of them their own text names. Reads the Excel files only, no database. Counts only.

    uv run pytest tests/integration/library/test_anthology_data.py -m data -s
"""

from __future__ import annotations

from collections import Counter

import pytest

from vedic.core.config import get_settings
from vedic.library.excel import list_files, read_sheet
from vedic.library.ingest import Scope, mantra_rows, mantra_words, records_and_sections, work_row
from vedic.library.tables import load_tables

pytestmark = pytest.mark.data

# Measured on the export of 17 November, 4 Dec 2026 (#283): of the 515 rows, 124 are named by
# their own text (15 quote the mantra whole, 109 by three words or more), 97 of them in searched
# works, and 3 of those on a mantra of the mini library.
NAMED = 124
NAMED_SEARCHED = 97
NAMED_IN_MINI = 3


def test_the_rows_own_text_names_the_mantra_of_124_anthology_rows() -> None:
    data_dir = get_settings().data_dir
    if not data_dir.is_dir():
        pytest.skip(f"no export at {data_dir}")
    tables = load_tables()
    scope = Scope.from_config()
    mini = frozenset(tables.mini_library)
    files = {found.name: found.path for found in list_files(data_dir)}
    mantras = [
        row
        for veda in ("rig", "sama", "yajur", "atharva")
        for row in mantra_rows(veda, read_sheet(files[veda]), tables)
    ]
    known = {row["mantra_id"] for row in mantras}
    words = mantra_words(mantras)
    counts: Counter[str] = Counter()
    for work in tables.works.values():
        if work.veda != "multi":
            continue
        sheet = read_sheet(files[work.work_id])
        searched = work_row(work, sheet, "0" * 64, scope)["searched"]
        before, _ = records_and_sections(work, sheet, known)
        after, _ = records_and_sections(work, sheet, known, words)
        for old, new in zip(before, after, strict=True):
            assert old["record_id"] == new["record_id"]  # no record's ID moves
            if old["mantra_id"] is None and new["mantra_id"] is not None:
                counts["named"] += 1
                counts["named, searched"] += searched
                counts["named, searched, mini"] += searched and new["mantra_id"] in mini
            elif old["mantra_id"] != new["mantra_id"]:
                counts["changed"] += 1
    print(f"\nanthology rows: {dict(sorted(counts.items()))}")
    assert counts["changed"] == 0  # a row that had its mantra keeps it
    assert counts["named"] == NAMED
    assert counts["named, searched"] == NAMED_SEARCHED
    assert counts["named, searched, mini"] == NAMED_IN_MINI
