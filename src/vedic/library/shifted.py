"""D-59: mantras whose seer, deity and metre cells hold another column's kind of name.

In the society's Atharvaveda file, the cells of 663 mantras in kands 14 to 19 read as if they
had moved one column: a metre under `Devata`, a seer under `Chhanda` (#62). The loader reads
the cells by their header names, so this is the export. Until the society says which column
is right, the lead decided (#63):

- the ingest records each such mantra in `data_issues` with the kind `shifted_details`;
- the lists of D-54 leave out the seer, deity and metre cells of these mantras;
- nothing else changes: the cells are stored as they are, and the mantras stay in search.

The rule is by code, with no judgement about names. A cell value belongs to the column where
it is found most often in the whole library, if it is found at least `MIN_SEEN` times. A
mantra is shifted when its deity cell holds a value that belongs to the metre column, or its
metre cell holds a value that belongs to the seer column.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from typing import NamedTuple

SHIFTED_KIND = "shifted_details"
MIN_SEEN = 3
COLUMNS = ("seer", "deity", "metre")


class DetailCells(NamedTuple):
    mantra_id: str
    seer: str | None
    deity: str | None
    metre: str | None


def home_columns(mantras: Iterable[DetailCells]) -> dict[str, str]:
    """For each cell value seen at least `MIN_SEEN` times, the column it is most often in.
    A tie goes to the column named first in `COLUMNS`."""
    seen: dict[str, Counter[str]] = defaultdict(Counter)
    for mantra in mantras:
        for column in COLUMNS:
            value = getattr(mantra, column)
            if value:
                seen[value][column] += 1
    homes: dict[str, str] = {}
    for value, counts in seen.items():
        top = max(counts.values())
        if top >= MIN_SEEN:
            homes[value] = next(column for column in COLUMNS if counts[column] == top)
    return homes


def shifted_mantras(mantras: Sequence[DetailCells]) -> dict[str, str]:
    """The shifted mantras of the whole library, each with what is wrong. Pass every mantra:
    the homes are counted over all of them."""
    homes = home_columns(mantras)
    found: dict[str, str] = {}
    for mantra in mantras:
        wrong = []
        if mantra.deity and homes.get(mantra.deity) == "metre":
            wrong.append("the deity cell holds a metre")
        if mantra.metre and homes.get(mantra.metre) == "seer":
            wrong.append("the metre cell holds a seer")
        if wrong:
            found[mantra.mantra_id] = "; ".join(wrong) + " (asked of the society, #63)"
    return found
