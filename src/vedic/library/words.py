"""The pada word index (task A2.1): every word of every mantra, from its pada text.

The words are the forms of `vedic.library.lists.pada_forms`, which the lists of D-54 also use:
split at the dandas, verse numbers and full stops, a colon after Devanagari read as the visarga,
punctuation at a word's edges dropped, a compound's avagraha kept. Each word keeps its position.
Its search key (rule 9, `vedic.core.text.search_key`) drops the accents and the avagraha too.

A run replaces the words of a mantra only when they changed, so a second run changes nothing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Engine, delete, insert, select

from vedic.core.text import search_key
from vedic.db import kb_tables as kb
from vedic.db import lib_tables as lib
from vedic.library.lists import pada_forms, word_key

Row = dict[str, Any]
BATCH = 5000


def word_rows(mantra_id: str, pada: str) -> list[Row]:
    """The rows of one mantra's pada text, in order, positions from 1."""
    return [
        {
            "mantra_id": mantra_id,
            "position": position,
            "form": form,
            "search_key": search_key(word_key(form)),
        }
        for position, form in enumerate(pada_forms(pada), start=1)
    ]


def changed_mantras(
    wanted: Mapping[str, Sequence[Row]], stored: Mapping[str, Sequence[tuple[int, str, str]]]
) -> list[str]:
    """The mantras whose rows differ from what is stored: new, changed or gone."""
    changed = []
    for mantra_id in sorted(set(wanted) | set(stored)):
        rows = [(r["position"], r["form"], r["search_key"]) for r in wanted.get(mantra_id, [])]
        if rows != list(stored.get(mantra_id, [])):
            changed.append(mantra_id)
    return changed


def run_words(engine: Engine) -> Counter[str]:
    """Build `kb.pada_words` from `lib.mantras`. Returns counts only."""
    counts: Counter[str] = Counter()
    m, w = lib.mantras, kb.pada_words
    with engine.begin() as conn:
        wanted: dict[str, list[Row]] = {}
        for mantra_id, pada in conn.execute(select(m.c.mantra_id, m.c.pada)):
            wanted[mantra_id] = word_rows(mantra_id, pada)
        stored: dict[str, list[tuple[int, str, str]]] = {}
        for row in conn.execute(
            select(w.c.mantra_id, w.c.position, w.c.form, w.c.search_key).order_by(
                w.c.mantra_id, w.c.position
            )
        ):
            stored.setdefault(row.mantra_id, []).append((row.position, row.form, row.search_key))
        changed = changed_mantras(wanted, stored)
        for start in range(0, len(changed), BATCH):
            part = changed[start : start + BATCH]
            conn.execute(delete(w).where(w.c.mantra_id.in_(part)))
            rows = [row for mantra_id in part for row in wanted.get(mantra_id, [])]
            if rows:
                conn.execute(insert(w), rows)
        counts["mantras"] = len(wanted)
        counts["words"] = sum(len(rows) for rows in wanted.values())
        counts["mantras_changed"] = len(changed)
        counts["no_words"] = sum(1 for rows in wanted.values() if not rows)
    return counts
