"""The keyword tokenizer, ported from the C2 benchmark (legacy/c2/common/text.py, `words`).

A token is a run of word characters in the search key of a text. Word characters are Python's
`\\w` plus the combining marks of the Indic blocks and the Vedic extensions, so matras, virama,
nukta and accent marks stay inside a word. Spaces, punctuation, the danda (U+0964), the double
danda (U+0965) and the abbreviation sign (U+0970) split words.

One change from C2, as ARCHITECTURE 7.7 asks: the text first becomes its search key
(`vedic.core.text.search_key`), so it is NFC and lower case, and joiners are removed. A word
that holds a joiner stays one token. C2 split it in two.

The same function makes the tokens of the index and of the question.

A visitor may paste text from the society's site, which still writes some Vedic signs as font
glyphs (private-use code points). The library is built with the 30 known ones as standard
characters (D-72, `vedic.library.glyphs`), so the text is mapped the same way first. Text
already standard is unchanged, so an index's tokens do not change.
"""

from __future__ import annotations

import re

from vedic.core.text import search_key
from vedic.library.glyphs import standard_glyphs

_WORD = re.compile(
    r"[\w"
    r"̀-ͯ"  # combining diacritical marks
    r"ऀ-ॣ"  # Devanagari letters, signs and matras, up to the danda
    r"०-९"  # Devanagari digits
    r"ॱ-ॿ"  # Devanagari letters after the abbreviation sign
    r"ঀ-৿"  # Bengali
    r"઀-૿"  # Gujarati
    r"᳐-᳿"  # Vedic extensions
    r"꣠-ꣿ"  # Devanagari extended
    r"]+"
)


def tokens(text: str) -> list[str]:
    """Return the keyword tokens of a text, in the order they appear."""
    return _WORD.findall(search_key(standard_glyphs(text)))
