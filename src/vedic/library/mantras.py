"""The mantra key. Ported from group_key in legacy/c2/common/verses.py.

The key is the mantra text in NFC with only letters and marks kept, and without the Vedic
accent marks. So spaces, punctuation, dandas and digits go, and so do the accents. Two
mantras with the same key have the same text. Many Samaveda, Yajurveda and Atharvaveda
mantras repeat a Rigveda mantra this way. The groups themselves are built in task A1.5.

The key is for matching only. It is never shown and never stored in place of the text.
"""

from __future__ import annotations

import unicodedata

# Devanagari stress signs, Vedic Extensions and Devanagari Extended.
_ACCENT_RANGES = ((0x0951, 0x0954), (0x1CD0, 0x1CFF), (0xA8E0, 0xA8FF))
# The Atharvaveda independent svarita is an accent, though Unicode makes it a spacing mark
# (Mc). C2 kept it in the key; since D-72 the build writes it for the most common font glyph
# in the accented columns, so it leaves the key as the other accents do (B on 387194b). The
# plain text holds none, so no same-text group changes.
_SPACING_ACCENTS = frozenset("᳡")


def is_vedic_accent(char: str) -> bool:
    """True for a combining Vedic accent mark, and for the Atharvaveda independent svarita."""
    code = ord(char)
    return char in _SPACING_ACCENTS or (
        unicodedata.category(char) == "Mn"
        and any(low <= code <= high for low, high in _ACCENT_RANGES)
    )


def mantra_key(text: str) -> str:
    """The key that two copies of the same mantra share. Pass the cleaned mantra text."""
    normal = unicodedata.normalize("NFC", text)
    return "".join(
        char
        for char in normal
        if unicodedata.category(char)[0] in "LM" and not is_vedic_accent(char)
    )
