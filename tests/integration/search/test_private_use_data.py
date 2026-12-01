"""#237: private-use font glyphs in the mantra text, and the exact lookup of a pasted mantra.

The stored text keeps the society's private-use characters (Unicode category `Co`), and a
visitor cannot type them. The exact arm compares text through `vedic.library.mantras.mantra_key`,
which keeps only letters and marks, so it drops them on both sides. This checks that on the full
library: each mantra whose plain text holds one is pasted as stored (as copied from the site)
and with the glyphs taken out (as typed or copied from elsewhere). Both must come back as
`exact` for that mantra. It also counts where the glyphs stand: inside a word, between two
Devanagari letters or marks, where one may stand for a letter, or at a word's edge.

No model, read only. Code points and counts only, to
../vedic-local/reports/b/private_use_full.json.

    uv run pytest tests/integration/search/test_private_use_data.py -m data -s
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from datetime import UTC, datetime

import pytest

from vedic.core.config import get_settings
from vedic.db import lib_read
from vedic.search.build import exact_index

pytestmark = pytest.mark.data


def private(char: str) -> bool:
    return unicodedata.category(char) == "Co"


def devanagari(char: str) -> bool:
    return "ऀ" <= char <= "ॿ" and unicodedata.category(char)[0] in "LM"


def test_a_pasted_mantra_finds_itself_with_or_without_its_private_use_glyphs() -> None:
    rows = [row for row in lib_read.mantras_for_lookup("full") if row.text]
    with_glyphs = [row for row in rows if any(private(char) for char in row.text)]
    if not with_glyphs:
        pytest.skip("no mantra text holds a private-use character")
    index = exact_index("full")

    def found_exact(text: str, mantra_id: str) -> bool:
        return any(m.mantra_id == mantra_id and m.tier == "exact" for m in index.match_text(text))

    as_stored = sum(found_exact(row.text, row.mantra_id) for row in with_glyphs)
    stripped = sum(
        found_exact("".join(c for c in row.text if not private(c)), row.mantra_id)
        for row in with_glyphs
    )
    places: Counter[str] = Counter()
    code_points: Counter[str] = Counter()
    for row in with_glyphs:
        text = row.text
        for at, char in enumerate(text):
            if not private(char):
                continue
            code_points[f"U+{ord(char):04X}"] += 1
            before = at > 0 and devanagari(text[at - 1])
            after = at + 1 < len(text) and devanagari(text[at + 1])
            places["inside a word" if before and after else "at a word's edge"] += 1
    report = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "full",
        "mantras": len(rows),
        "mantras_with_glyphs_in_text": len(with_glyphs),
        "by_veda": dict(Counter(row.mantra_id.split("/")[0] for row in with_glyphs)),
        "found_exact_as_stored": as_stored,
        "found_exact_without_glyphs": stripped,
        "glyph_places": dict(places),
        "code_points_most_common": dict(code_points.most_common(10)),
    }
    out = get_settings().local_dir / "reports" / "b" / "private_use_full.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert as_stored == len(with_glyphs)
    assert stripped == len(with_glyphs)
