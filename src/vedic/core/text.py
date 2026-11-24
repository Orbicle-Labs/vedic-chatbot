"""Text normalisation used everywhere.

Two forms of a text exist and must not be mixed up:
- stored text: what we keep and show. NFC, cleaned, joiners kept.
- search key: what we match on. Stored text with joiners removed, lower-cased, spaces collapsed.

The fuller rules from the C2 benchmark (placeholder cells, accent removal for mantra keys)
are ported from legacy/c2/common/text.py and verses.py by session A.
"""

from __future__ import annotations

import re
import unicodedata

# Characters that never belong in stored text.
_NEVER = dict.fromkeys(map(ord, "​﻿⁠­"))  # ZWSP, BOM, word joiner, soft hyphen
# Joiners are legitimate in Indic scripts, so they stay in stored text and leave search keys.
_JOINERS = dict.fromkeys(map(ord, "‌‍"))  # ZWNJ, ZWJ
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t ]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    """Return the form we store: NFC, no control or hidden characters, tidy spacing."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text).translate(_NEVER)
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def search_key(text: str) -> str:
    """Return the form we match on. Never show or store this in place of the text."""
    text = clean_text(text).translate(_JOINERS).lower()
    return " ".join(text.split())
