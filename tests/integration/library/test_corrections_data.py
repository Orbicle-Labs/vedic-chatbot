"""D-70 on the Atharvaveda block (#283) on the real export: how many fields of the 776 left-out
mantras Pt. Jaydev Sharma's bhashya confirms. Reads the Excel files only, no database. Counts
only.

    uv run pytest tests/integration/library/test_corrections_data.py -m data -s
"""

from __future__ import annotations

from collections import Counter

import pytest

from vedic.core.config import get_settings
from vedic.library.corrections import SOURCE_WORK, corrections, known_words
from vedic.library.excel import list_files, read_sheet
from vedic.library.ingest import mantra_rows, records_and_sections
from vedic.library.shifted import DetailCells, is_left_out
from vedic.library.tables import load_tables

pytestmark = pytest.mark.data

# Measured on the export of 17 November, 4 Dec 2026 (#283): the seer in 448 block mantras and
# 19/71/1, the deity in 277 and 19/71/1, the metre in 161; 16 mantras have no row in the source.
# A seer or deity named only beside a word that is no known name of its kind confirms nothing
# (d6adf60): 82 deities so, until the lead said yes for the 80 of atharva/18/4 that a person
# read (READ_BY_A_PERSON); the 2 of atharva/14/1, across a comma of the source, stay out.
EXPECTED = {
    "seer from Chhanda": 448,
    "seer from Rishi": 1,
    "deity from Rishi": 277,
    "deity from Devata": 1,
    "metre from Devata": 161,
}
NO_SOURCE_ROW = 16


def test_the_bhashya_confirms_the_fields_it_names_in_their_place() -> None:
    data_dir = get_settings().data_dir
    if not data_dir.is_dir():
        pytest.skip(f"no export at {data_dir}")
    tables = load_tables()
    files = {found.name: found.path for found in list_files(data_dir)}
    rows = [
        row
        for veda in ("rig", "sama", "yajur", "atharva")
        for row in mantra_rows(veda, read_sheet(files[veda]), tables)
    ]
    records, _ = records_and_sections(
        tables.works[SOURCE_WORK], read_sheet(files[SOURCE_WORK]), {r["mantra_id"] for r in rows}
    )
    source: dict[str, tuple[str, str]] = {}
    for record in records:
        if record["mantra_id"]:
            details = " ".join(record["details"].values())
            source.setdefault(record["mantra_id"], (details, record["record_id"]))
    known = known_words(
        DetailCells(r["mantra_id"], r["seer"], r["deity"], r["metre"])
        for r in rows
        if not is_left_out(r["mantra_id"])
    )
    counts: Counter[str] = Counter()
    headed: list[tuple[str, str]] = []
    for row in rows:
        if not is_left_out(row["mantra_id"]):
            continue
        if row["mantra_id"] not in source:
            counts["no source row"] += 1
            continue
        cells = DetailCells(row["mantra_id"], row["seer"], row["deity"], row["metre"])
        for found in corrections(cells, *source[row["mantra_id"]], known):
            counts[f"{found.field} from {found.given_column}"] += 1
            if row["mantra_id"] == "atharva/19/71/1":
                headed.append((found.field, found.given_column))
    print(f"\ncorrections: {dict(sorted(counts.items()))}")
    assert counts.pop("no source row") == NO_SOURCE_ROW
    assert dict(counts) == EXPECTED
    assert headed == [("seer", "Rishi"), ("deity", "Devata")]
