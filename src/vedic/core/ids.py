"""IDs. The export has no record IDs, so we make stable ones ourselves.

mantra_id   rig/1/1/1, sama/1245, yajur/40/1, atharva/3/20/8 or atharva/8/10/4/15.
            A four-part Atharvaveda reference keeps a paryaya of 0 as the export writes it:
            atharva/1/16/0/3. No other part is ever 0.
work_id     the Excel file name without its extension, exactly as it is
record_id   <work_id>|<mantra_id>|<occurrence>     one mantra in one work
            <work_id>|row/<excel row>|1          a row that names no single mantra
passage_id  the hash of the passage text and its record_id, 20 hex characters
            (vedic.library.passages). The same text in the same record keeps its ID.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

VEDAS: tuple[str, ...] = ("rig", "sama", "yajur", "atharva")
_PARTS_ALLOWED: dict[str, tuple[int, ...]] = {
    "rig": (3,),
    "sama": (1,),
    "yajur": (2,),
    "atharva": (3, 4),
}


def mantra_id(veda: str, parts: Sequence[int]) -> str:
    if veda not in _PARTS_ALLOWED:
        raise ValueError(f"unknown veda: {veda!r}")
    if len(parts) not in _PARTS_ALLOWED[veda]:
        raise ValueError(f"{veda} reference needs {_PARTS_ALLOWED[veda]} parts, got {len(parts)}")
    for index, part in enumerate(parts):
        paryaya = veda == "atharva" and len(parts) == 4 and index == 2
        if part < (0 if paryaya else 1):
            raise ValueError("reference parts start at 1, except an Atharvaveda paryaya of 0")
    return "/".join([veda, *(str(part) for part in parts)])


def parse_mantra_id(value: str) -> tuple[str, tuple[int, ...]]:
    veda, *rest = value.split("/")
    parts = tuple(int(piece) for piece in rest)
    mantra_id(veda, parts)  # validates
    return veda, parts


def record_id(work_id: str, mantra: str, occurrence: int = 1) -> str:
    return f"{work_id}|{mantra}|{occurrence}"


def content_hash(*parts: str, length: int = 20) -> str:
    """Hash of the given parts. Pass the text first, then anything that changes its meaning,
    such as a prompt version or a model name."""
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return digest[:length]
