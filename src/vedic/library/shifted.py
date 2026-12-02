"""D-59 and D-66: the Atharvaveda mantras whose seer, deity and metre cells are left out.

In the society's Atharvaveda file, the seer, deity and metre cells of a whole block read as if
they stand in other columns: the seer under `Chhanda`, the deity under `Rishi`, the metre under
`Devata` (#62, #224). The block is every mantra of kands 14 to 18, Excel rows 3793 to 4567,
775 mantras. The loader reads the cells by their header names, so this is the export. Until
the society says which column is right, the lead decided (D-59, widened by D-66 on #224):

- the left-out mantras are the whole block and 19/71/1, 776 in all, given by reference;
- the ingest records each of them in `data_issues` with the kind `shifted_details`;
- the lists of D-54 leave out their seer, deity and metre cells;
- the study cards and the sets are written without those three cells, under a key of their
  own, and search never uses a card or a set written before with them (4.5);
- nothing else changes: the cells are stored as they are, and the mantras stay in search.

`name_signs` is D-59's first rule, kept as a check of the export: a mantra whose deity cell
holds a metre, or whose metre cell holds a seer. A cell value belongs to the column where it is
found most often in the whole library, if it is found at least `MIN_SEEN` times. On the export
of 17 November it flags 663 mantras, all of them left out. Names found nowhere else in the
library escape it, so it cannot find the whole block itself (#224).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from typing import NamedTuple

SHIFTED_KIND = "shifted_details"
MIN_SEEN = 3
COLUMNS = ("seer", "deity", "metre")

BLOCK_KANDS = range(14, 19)  # Atharvaveda kands 14 to 18: Excel rows 3793 to 4567
ALSO_LEFT_OUT = frozenset({"atharva/19/71/1"})  # flagged by name_signs; out until the society says
BLOCK_DETAIL = (
    "in Atharvaveda kands 14 to 18, where the seer, deity and metre cells stand in other columns"
    " (asked of the society, D-66, #224)"
)
ALSO_DETAIL = "the deity cell holds a metre (D-59); left out until the society answers (D-66, #224)"
# Joins the key of a card or a set written for a left-out mantra without its three cells (4.5),
# so that one written before with them is never taken for done. Other keys do not change.
# The keys hold the IDs, not the cells that were sent. So a rule, for whatever changes the 776
# (the society's answer, a widened or narrowed block): every mantra it touches gets a new mark,
# never none. A mantra that left the 776 with no mark would take back its key from before 4.5,
# and a card written then with the shifted cells would count as done and be served again. Do not
# key on the cells instead: that would send all 200 pilot cards again.
LEFT_OUT_KEY = "details-left-out:D-66"


class DetailCells(NamedTuple):
    mantra_id: str
    seer: str | None
    deity: str | None
    metre: str | None


def in_block(mantra_id: str) -> bool:
    """True for every Atharvaveda mantra of kands 14 to 18, a paryay part 0 included."""
    parts = mantra_id.split("/")
    return (
        len(parts) > 1
        and parts[0] == "atharva"
        and parts[1].isdigit()
        and int(parts[1]) in BLOCK_KANDS
    )


def is_left_out(mantra_id: str) -> bool:
    """True for the 776 left-out mantras, by ID: the block and 19/71/1 (D-66)."""
    return in_block(mantra_id) or mantra_id in ALSO_LEFT_OUT


def shifted_mantras(mantras: Sequence[DetailCells]) -> dict[str, str]:
    """The left-out mantras among those given, each with why. Decided by reference, not by the
    cells: the whole block and 19/71/1 (D-66)."""
    found: dict[str, str] = {}
    for mantra in mantras:
        if in_block(mantra.mantra_id):
            found[mantra.mantra_id] = BLOCK_DETAIL
        elif mantra.mantra_id in ALSO_LEFT_OUT:
            found[mantra.mantra_id] = ALSO_DETAIL
    return found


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


def name_signs(mantras: Sequence[DetailCells]) -> dict[str, str]:
    """The mantras whose cells show D-59's signs, each with its signs. Pass every mantra: the
    homes are counted over all of them. A seer cell holding a deity is no sign, because a deity
    can be the seer of a hymn."""
    homes = home_columns(mantras)
    found: dict[str, str] = {}
    for mantra in mantras:
        signs = []
        if mantra.deity and homes.get(mantra.deity) == "metre":
            signs.append("the deity cell holds a metre")
        if mantra.metre and homes.get(mantra.metre) == "seer":
            signs.append("the metre cell holds a seer")
        if signs:
            found[mantra.mantra_id] = "; ".join(signs)
    return found
