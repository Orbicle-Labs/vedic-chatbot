"""Loose text keys for checking AI-written sets. Ported from norm, tokens and find_quote in
legacy/c2/D/dutil.py.

Used only to check what a model wrote against stored text. Nothing here changes stored text.
"""

from __future__ import annotations

import re
import unicodedata

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))
_PUNCT = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "-",
        " ": " ",
        "|": "।",
        "॥": "।।",
    }
)


def norm(text: str) -> str:
    """NFC, no zero-width characters, one form of quotes, dashes and dandas, single spaces."""
    text = unicodedata.normalize("NFC", text).translate(_ZERO_WIDTH).translate(_PUNCT)
    return re.sub(r"\s+", " ", text).strip()


def _is_separator(char: str) -> bool:
    if char.isspace():
        return True
    return unicodedata.category(char)[0] in "PSZ" or char in "।॥"


def tokens_with_spans(text: str) -> list[tuple[str, int, int]]:
    """Words split at spaces, punctuation and symbols, never inside a word: vowel signs and
    viramas stay attached. Each word is casefolded, with its start and end in `text`."""
    out: list[tuple[str, int, int]] = []
    start: int | None = None
    for index, char in enumerate(text):
        if _is_separator(char):
            if start is not None:
                out.append((text[start:index].casefold(), start, index))
                start = None
        elif start is None:
            start = index
    if start is not None:
        out.append((text[start:].casefold(), start, len(text)))
    return out


def tokens(text: str) -> list[str]:
    return [token for token, _, _ in tokens_with_spans(norm(text))]


def find_quote(passage: str, quote: str) -> tuple[int, int] | None:
    """Where a quote sits in a passage, word for word after `norm`: its words must be a run of
    the passage's words. Returns the span in `norm(passage)`, or None."""
    spans = tokens_with_spans(norm(passage))
    wanted = tokens(quote)
    if not wanted or len(wanted) > len(spans):
        return None
    words = [token for token, _, _ in spans]
    size = len(wanted)
    for index in range(len(words) - size + 1):
        if words[index] == wanted[0] and words[index : index + size] == wanted:
            return spans[index][1], spans[index + size - 1][2]
    return None
