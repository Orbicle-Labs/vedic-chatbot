"""#237: private-use font glyphs in the mantra text, and the exact lookup of a pasted mantra.

The stored text keeps the society's private-use characters (Unicode category `Co`), and a
visitor cannot type them. The exact arm compares text through `vedic.library.mantras.mantra_key`,
which keeps only letters and marks, so it drops them on both sides. This checks that on the full
library, for each text the exact arm keys: the plain text, the pada text and the accented text.
Each mantra whose text of that kind holds a glyph is pasted as stored (as copied from the site)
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
from typing import Any

import pytest

from vedic.core.config import get_settings
from vedic.db import lib_read
from vedic.search.build import exact_index

pytestmark = pytest.mark.data


def private(char: str) -> bool:
    return unicodedata.category(char) == "Co"


def devanagari(char: str) -> bool:
    return "\u0900" <= char <= "\u097f" and unicodedata.category(char)[0] in "LM"


FIELDS = {"text": "text", "pada": "pada", "accented": "text_accented"}  # as `exact_index` keys


def test_a_pasted_mantra_finds_itself_with_or_without_its_private_use_glyphs() -> None:
    rows = lib_read.mantras_for_lookup("full")
    index = exact_index("full")

    def found_exact(text: str, mantra_id: str) -> bool:
        return any(m.mantra_id == mantra_id and m.tier == "exact" for m in index.match_text(text))

    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "library": "full",
        "mantras": len(rows),
    }
    missed: dict[str, tuple[int, int]] = {}
    for name, field in FIELDS.items():
        texts = [(row.mantra_id, getattr(row, field) or "") for row in rows]
        with_glyphs = [(m, text) for m, text in texts if any(private(c) for c in text)]
        as_stored = sum(found_exact(text, m) for m, text in with_glyphs)
        stripped = sum(
            found_exact("".join(c for c in text if not private(c)), m) for m, text in with_glyphs
        )
        places: Counter[str] = Counter()
        code_points: Counter[str] = Counter()
        for _, text in with_glyphs:
            for at, char in enumerate(text):
                if not private(char):
                    continue
                code_points[f"U+{ord(char):04X}"] += 1
                before = at > 0 and devanagari(text[at - 1])
                after = at + 1 < len(text) and devanagari(text[at + 1])
                places["inside a word" if before and after else "at a word's edge"] += 1
        report[name] = {
            "mantras_with_glyphs": len(with_glyphs),
            "by_veda": dict(Counter(m.split("/")[0] for m, _ in with_glyphs)),
            "found_exact_as_stored": as_stored,
            "found_exact_without_glyphs": stripped,
            "glyph_places": dict(places),
            "code_points_most_common": dict(code_points.most_common(10)),
        }
        missed[name] = (len(with_glyphs) - as_stored, len(with_glyphs) - stripped)
    out = get_settings().local_dir / "reports" / "b" / "private_use_full.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert report["text"]["mantras_with_glyphs"] > 0, "no mantra text holds a glyph any more"
    assert missed == {name: (0, 0) for name in FIELDS}
