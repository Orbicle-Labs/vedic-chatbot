"""Stable IDs. The export has no record IDs, so we make them from what does not change.

mantra_id   rig/1/1/1, sama/1245, yajur/40/1, atharva/3/20/8 or atharva/8/10/4/15
work_id     the Excel file name without its extension, exactly as it is
record_id   <work_id>|<mantra_id>|<occurrence>   one work's commentary on one mantra
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

VEDAS: tuple[str, ...] = ("rig", "sama", "yajur", "atharva")

# How many numbers a reference has in each Veda.
REF_PARTS: dict[str, tuple[int, ...]] = {
    "rig": (3,),  # mandala / sukta / mantra
    "sama": (1,),  # mantra number
    "yajur": (2,),  # adhyaya / mantra
    "atharva": (3, 4),  # kanda / sukta / mantra, or kanda / sukta / paryaya / mantra
}


def mantra_id(veda: str, parts: Sequence[int]) -> str:
    if veda not in REF_PARTS:
        raise ValueError(f"unknown veda: {veda!r}")
    if len(parts) not in REF_PARTS[veda]:
        raise ValueError(f"{veda} reference needs {REF_PARTS[veda]} parts, got {len(parts)}")
    for position, part in enumerate(parts):
        # An Atharvaveda paryaya may be 0 in the export (18 mantras, such as 1/16/0/3).
        lowest = 0 if (veda == "atharva" and len(parts) == 4 and position == 2) else 1
        if part < lowest:
            raise ValueError(f"reference part {position + 1} must be at least {lowest}")
    return "/".join([veda, *(str(part) for part in parts)])


def parse_mantra_id(value: str) -> tuple[str, tuple[int, ...]]:
    veda, *rest = value.split("/")
    try:
        parts = tuple(int(piece) for piece in rest)
    except ValueError as error:
        raise ValueError(f"not a mantra id: {value!r}") from error
    mantra_id(veda, parts)  # validates
    return veda, parts


def mantra_sort_key(value: str) -> tuple[int, tuple[int, ...]]:
    """Library order: Rig, Sama, Yajur, Atharva, then by number."""
    veda, parts = parse_mantra_id(value)
    return VEDAS.index(veda), parts


def record_id(work_id: str, mantra: str, occurrence: int = 1) -> str:
    return f"{work_id}|{mantra}|{occurrence}"


def content_hash(*parts: str, length: int = 20) -> str:
    """Hash of the given parts.

    Pass the text first, then anything that changes what is derived from it, such as a
    prompt version or a model name. Derived items are keyed by this hash, so running a step
    twice neither duplicates them nor pays twice.
    """
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return digest[:length]
