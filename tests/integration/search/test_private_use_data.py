"""#237 and D-72: a mantra pasted from the society's site, font glyphs and all, finds itself.

The society's cells write some Vedic signs as font glyphs (private-use code points, Unicode
category `Co`). Since D-72 the library is built with the 30 known ones as standard characters
(`vedic.library.glyphs`, inside `clean_cell`), and the question side maps them the same way
(`vedic.search.tokens`). So a visitor who copies a mantra from the site, glyphs and all, gets
the same key as the stored mantra.

This checks that on every Veda's Excel file, with no database:
- the exact index is built from the cells as ingest stores them (plain columns `plain=True`);
- each mantra whose plain text, plain pada or accented text holds a glyph is pasted as the
  cell reads (as copied from the site);
- each must come back as `exact` for that mantra, or for a mantra of the same text.

It also counts the glyphs per column, and what is left after the build: only the five
unknown code points. Code points and counts only, to
../vedic-local/reports/b/private_use_full.json.

    uv run pytest tests/integration/search/test_private_use_data.py -m data -s
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import pytest

from vedic.core.config import get_settings
from vedic.core.ids import mantra_id
from vedic.library.clean import clean_cell
from vedic.library.excel import read_sheet
from vedic.library.refs import parse_ref
from vedic.library.tables import REF_COLUMN, load_tables
from vedic.search.exact import MantraText, MantraTextIndex

pytestmark = pytest.mark.data

PASTED = ("text", "pada", "text_accented")  # the columns the exact arm keys


def private(text: str) -> list[str]:
    return [char for char in text if unicodedata.category(char) == "Co"]


def test_a_mantra_pasted_from_the_site_with_its_glyphs_finds_itself() -> None:
    settings = get_settings()
    tables = load_tables()
    columns = tables.mantra_columns
    raw: dict[str, dict[str, str]] = {}
    stored: list[MantraText] = []
    for veda, table in tables.mantra_tables.items():
        for row in read_sheet(settings.data_dir / table.file).rows:
            parts = parse_ref(row.cells.get(REF_COLUMN, ""))
            if parts is None:
                continue
            key = mantra_id(veda, parts)
            cells = {
                "text": row.cells.get(columns.text, ""),
                "text_accented": row.cells.get(columns.text_accented, ""),
                "pada": row.cells.get(columns.pada, ""),
                "pada_accented": row.cells.get(columns.pada_accented, ""),
            }
            raw[key] = cells
            # As ingest stores them and `build.exact_index` reads them: no fallback (A on #298).
            text = clean_cell(cells["text"], plain=True)
            pada = clean_cell(cells["pada"], plain=True)
            stored.append(MantraText(key, text, pada, clean_cell(cells["text_accented"])))
    index = MantraTextIndex(stored)

    def found_exact(pasted: str, wanted: str) -> bool:
        return any(
            m.tier == "exact" and (m.mantra_id == wanted or index.same_text(m.mantra_id, wanted))
            for m in index.match_text(pasted)
        )

    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "the Excel files, cleaned as ingest stores them (D-72)",
        "mantras": len(raw),
    }
    misses: dict[str, list[str]] = {}
    for column in PASTED:
        with_glyphs = [(m, cells[column]) for m, cells in raw.items() if private(cells[column])]
        missed = [m for m, cell in with_glyphs if not found_exact(cell, m)]
        misses[column] = missed
        report[column] = {
            "mantras_with_glyphs_in_the_cell": len(with_glyphs),
            "found_exact_as_pasted": len(with_glyphs) - len(missed),
            "missed_ids": missed[:20],
        }
    left = Counter(
        f"U+{ord(char):04X}"
        for row in stored
        for field in (row.text, row.pada, row.accented)
        for char in private(field)
    )
    report["glyphs_left_after_the_build"] = dict(left.most_common())
    out = settings.local_dir / "reports" / "b" / "private_use_full.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert report["text"]["mantras_with_glyphs_in_the_cell"] > 0, "the cells hold no glyph any more"
    assert misses == {column: [] for column in PASTED}
