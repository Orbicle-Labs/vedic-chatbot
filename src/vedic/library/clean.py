"""Cleaning one Excel cell into stored text. Ported from legacy/c2/common/text.py.

The shared `vedic.core.text.clean_text` gives NFC and tidy spacing. This module first removes
what the export holds besides text: filler cells such as "missing" or "N/A", `<br>` and other
HTML tags, control and hidden characters, and the wider Unicode spaces. Control and hidden
characters go before NFC is applied, so the result is NFC even when one of them sat between
a letter and its accent mark.

The 30 known font glyphs become standard characters before NFC too (D-72,
`vedic.library.glyphs`). A plain column, the plain mantra text or the plain pada, takes them
without their accent marks.
"""

from __future__ import annotations

import re

from vedic.core.text import clean_text
from vedic.library.glyphs import standard_glyphs
from vedic.library.tables import CellRule

# Filler cells found by the C2 audit: "missing" 16k, "N/A" 5.8k, '"Missing"' 587, "NA", "x".
FILLERS = frozenset(
    {"n/a", "na", "null", "none", "undefined", "nan", "-", "—", "missing", '"missing"', "x"}
)

_BR = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_TAG = re.compile(
    r"</?(?:p|div|span|b|i|u|strong|em|font|sup|sub|a|li|ul|ol|table|tr|td|th|h\d|img)\b[^>]*>",
    re.IGNORECASE,
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Zero-width space, byte order mark, word joiner, soft hyphen. ZWJ and ZWNJ are kept.
_HIDDEN = dict.fromkeys(map(ord, "​﻿⁠­"))
# Spaces other than the plain space, tab and no-break space, which clean_text handles itself.
_WIDE_SPACES = re.compile(r"[ -   　]")


def is_filler(cell: str) -> bool:
    """True for a cell that holds only a filler word such as "missing" or "N/A"."""
    return cell.strip().lower() in FILLERS


def clean_cell(cell: str, *, plain: bool = False) -> str:
    """One cell as stored text. A filler cell becomes the empty string. `plain` is for the
    plain mantra text and the plain pada, which hold no accent marks."""
    if not cell or is_filler(cell):
        return ""
    text = cell.replace("\r\n", "\n").replace("\r", "\n")
    text = _BR.sub("\n", text)
    text = _TAG.sub("", text)
    text = _CONTROL.sub("", text).translate(_HIDDEN)
    text = standard_glyphs(text, plain=plain)
    text = _WIDE_SPACES.sub(" ", text)
    text = clean_text(text)
    return "" if is_filler(text) else text


def clean_commentary_cell(cell: str, rule: CellRule | None = None) -> str:
    """A commentary cell as stored text. A cell that its column's rule drops becomes empty."""
    text = clean_cell(cell)
    if text and rule is not None and rule.drops(text):
        return ""
    return text
