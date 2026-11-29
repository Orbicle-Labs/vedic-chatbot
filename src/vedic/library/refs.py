"""Reading the mantra reference cell. Ported from norm_ref and ref_collection in
legacy/c2/common/load.py.

A reference is one to four numbers joined by "/", as in "1/2/3". The number of parts says
which Vedas it can belong to. Turning it into a mantra_id is `vedic.core.ids.mantra_id`.
"""

from __future__ import annotations

import re

from vedic.library.tables import Veda

_SPACE = re.compile(r"\s+")
_VERSE_NUMBER = re.compile(r"॥\d*॥$")  # "1/2/3 ॥ 3 ॥": a trailing verse number in double dandas
_REF = re.compile(r"\d+(?:/\d+){0,3}")

_VEDAS_BY_PARTS: dict[int, tuple[Veda, ...]] = {
    1: ("sama",),
    2: ("yajur",),
    3: ("rig", "atharva"),
    4: ("atharva",),
}


def parse_ref(cell: str) -> tuple[int, ...] | None:
    """The numbers of a reference cell, or None if the cell is not a reference.

    Leading zeros go, and Devanagari digits count as digits.
    """
    compact = _VERSE_NUMBER.sub("", _SPACE.sub("", cell))
    if not _REF.fullmatch(compact):
        return None
    return tuple(int(part) for part in compact.split("/"))


def ref_text(parts: tuple[int, ...]) -> str:
    """The canonical form of a reference: "1/2/3"."""
    return "/".join(str(part) for part in parts)


def vedas_for(parts: tuple[int, ...]) -> tuple[Veda, ...]:
    """The Vedas a reference of this shape can belong to. Empty for any other shape."""
    return _VEDAS_BY_PARTS.get(len(parts), ())
