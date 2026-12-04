"""The font glyphs left in the society's cells (D-72, #237): 30 private-use code points, as the
standard characters they stand for.

The cells were typed with the Siddhanta font and its forerunner Chandas, which draw some Vedic
signs from private-use code points. The lead tab's study (#237) read what 30 of them stand for,
from the library's own other forms of the same mantras and from the font: 22 certain and 8
likely. The lead said yes to replacing them (D-72). They are replaced when the library is built,
never in the Excel files. The 5 code points nobody could read (U+F193, U+F197, U+F1AA, U+F1C9,
U+F701) stay as they are.

The plain columns, the plain mantra text and the plain pada, hold no accent marks: A found 2 in
the whole library, against thousands in the accented columns. Where the society's plain text
writes a kampa with standard characters, it keeps the digit and drops its two strokes (A's
count on #237). So a plain column takes each standard sequence without its accent marks.
"""

from __future__ import annotations

GLYPHS: dict[str, str] = {
    "": "᳡",  # VEDIC TONE ATHARVAVEDIC INDEPENDENT SVARITA
    "": "ᳬं",  # VEDIC SIGN ANUSVARA VAMAGOMUKHA WITH TAIL, ANUSVARA (likely)
    "": "३॒॑",  # DIGIT THREE, ANUDATTA, UDATTA: the kampa
    "": "१॒॑",  # DIGIT ONE, ANUDATTA, UDATTA: the kampa
    "": "ऽ",  # AVAGRAHA
    "": "ऋ",  # LETTER VOCALIC R
    "": "॒",  # STRESS SIGN ANUDATTA
    "": "॒",  # STRESS SIGN ANUDATTA
    "": "५",  # DIGIT FIVE
    "": "꣡",  # COMBINING DEVANAGARI DIGIT ONE (likely)
    "": "दॄ",  # LETTER DA, VOWEL SIGN VOCALIC RR
    "": "꣢",  # COMBINING DEVANAGARI DIGIT TWO
    "": "꣣",  # COMBINING DEVANAGARI DIGIT THREE
    "": "ꣳ",  # CANDRABINDU VIRAMA
    "": "꣡",  # COMBINING DEVANAGARI DIGIT ONE
    "": "꣬",  # COMBINING DEVANAGARI LETTER KA (likely)
    "": "ः",  # VISARGA
    "": "ᳪं",  # VEDIC SIGN ANUSVARA BAHIRGOMUKHA, ANUSVARA (likely)
    "": "ᳫं",  # VEDIC SIGN ANUSVARA VAMAGOMUKHA, ANUSVARA (likely)
    "": "꣢꣯",  # COMBINING DIGIT TWO, COMBINING LETTER RA (likely)
    "": "शॄ",  # LETTER SHA, VOWEL SIGN VOCALIC RR
    "": "ᳲ",  # VEDIC SIGN ARDHAVISARGA
    "": "ᳩं",  # VEDIC SIGN ANUSVARA ANTARGOMUKHA, ANUSVARA (likely)
    "": "꣡",  # COMBINING DEVANAGARI DIGIT ONE
    "": "ॠ",  # LETTER VOCALIC RR
    "": "५",  # DIGIT FIVE
    "": "ᳬं",  # VEDIC SIGN ANUSVARA VAMAGOMUKHA WITH TAIL, ANUSVARA (likely)
    "": "᳖",  # VEDIC TONE YAJURVEDIC INDEPENDENT SVARITA
    "": "꣣",  # COMBINING DEVANAGARI DIGIT THREE
    "": "प्",  # LETTER PA, VIRAMA
}
UNREAD = frozenset("")

# The accent marks among the replacements. None of them goes into a plain column.
ACCENT_MARKS = frozenset("॒᳖॑᳡꣡꣢꣣꣬꣯")

# A kampa with its strokes, then the anudatta on its own, would write the anudatta twice: the
# second one is dropped (#237, 38 places).
_DOUBLE_ANUDATTA = ("", "")

_FULL = str.maketrans(GLYPHS)
_PLAIN = str.maketrans(
    {glyph: "".join(ch for ch in seq if ch not in ACCENT_MARKS) for glyph, seq in GLYPHS.items()}
)


def standard_glyphs(text: str, *, plain: bool = False) -> str:
    """`text` with the 30 known font glyphs as standard characters; for a plain column without
    their accent marks. The result is not yet NFC: the cell cleaner normalises after it."""
    return text.replace(*_DOUBLE_ANUDATTA).translate(_PLAIN if plain else _FULL)
