"""Text rules used everywhere.

Two forms of a text exist and must not be mixed up:

- stored text, what we keep and show: NFC, cleaned, joiners kept (`clean_text`, `clean_cell`);
- search keys, what we match on: lower-cased, joiners removed, spaces collapsed
  (`search_key`, `words`, `same_text_key`). A search key is never shown or stored as text.

The cell cleaning, sentence split and tokenizer were measured in the C2 benchmark and are
kept as they were, so their numbers still hold.
"""

from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------- stored text

# Characters that never belong in stored text: zero-width space, BOM, word joiner, soft hyphen.
_NEVER = dict.fromkeys(map(ord, "​﻿⁠­"))
# Joiners are legitimate in Indic scripts. They stay in stored text and leave search keys.
_JOINERS = dict.fromkeys(map(ord, "‌‍"))
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t  - 　]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_BR = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_TAGS = re.compile(
    r"</?(?:p|div|span|b|i|u|strong|em|font|sup|sub|a|li|ul|ol|table|tr|td|th|h\d|img)\b[^>]*>",
    re.IGNORECASE,
)

# Cells that hold no text, as found in the export.
PLACEHOLDERS = frozenset(
    {
        "",
        "n/a",
        "na",
        "null",
        "none",
        "undefined",
        "nan",
        "-",
        "—",
        "missing",
        '"missing"',
        "x",
        ".",
    }
)


def clean_text(text: str) -> str:
    """The form we store: NFC, no control or hidden characters, tidy spacing."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text).translate(_NEVER)
    text = "\n".join(_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def clean_cell(value: object) -> str:
    """One spreadsheet cell to stored text. Placeholder cells and markup become ``""``."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value)
    if text.strip().lower() in PLACEHOLDERS:
        return ""
    text = _TAGS.sub("", _BR.sub("\n", text))
    text = clean_text(text)
    return "" if text.lower() in PLACEHOLDERS else text


# ---------------------------------------------------------------- sentences

# A sentence ends after a danda or double danda (with an optional verse number such as
# "॥१॥" or "। 3 ।"), after ? or !, after a full stop followed by a space (not a list number
# such as "७." or "3."), or at a line break.
_SENTENCE_END = re.compile(r"(?:[।॥]+(?:\s*[0-9०-९]+\s*[।॥]+)?|[?!]+|(?<![0-9०-९])\.(?=\s)|\n+)")

# Bump when the rule above changes. Logged with every answer, because sentence numbers
# shown to the writer depend on it.
SENTENCE_RULE_VERSION = 1


def _trimmed(text: str, start: int, end: int) -> tuple[int, int] | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if end > start else None


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` of each sentence, without surrounding space. Covers all non-space text."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        span = _trimmed(text, start, match.end())
        if span:
            spans.append(span)
        start = match.end()
    span = _trimmed(text, start, len(text))
    if span:
        spans.append(span)
    return spans


def sentences(text: str) -> list[str]:
    return [text[start:end] for start, end in sentence_spans(text)]


# ---------------------------------------------------------------- search keys

# Word characters: \w plus the combining marks of the Indic blocks and Vedic extensions.
# Danda (U+0964), double danda (U+0965) and the abbreviation sign (U+0970) separate words.
_WORD = re.compile("[\\ẁ-ͯऀ-ॣ०-९ॱ-ॿঀ-৿઀-૿᳐-᳿꣠-ꣿ]+")


def search_key(text: str) -> str:
    """The form we match on. Never shown or stored in place of the text."""
    text = clean_text(text).translate(_JOINERS).lower()
    return " ".join(text.split())


def words(text: str) -> list[str]:
    """Split on spaces, punctuation and danda, never inside a word (the C2 tokenizer).

    Combining marks (vowel signs, virama, nukta, Vedic accents) stay inside the word.
    """
    return [
        w.lower() for w in _WORD.findall(unicodedata.normalize("NFC", text).translate(_JOINERS))
    ]


def _is_accent(char: str) -> bool:
    code = ord(char)
    return unicodedata.category(char) == "Mn" and (
        0x0951 <= code <= 0x0954 or 0x1CD0 <= code <= 0x1CFF or 0xA8E0 <= code <= 0xA8FF
    )


def strip_accents(text: str) -> str:
    """Remove Vedic accent marks. Other combining marks stay."""
    return "".join(char for char in unicodedata.normalize("NFC", text) if not _is_accent(char))


def same_text_key(text: str) -> str:
    """Letters and marks only, without accents. Mantras with the same key have the same text."""
    cleaned = clean_cell(text)
    return "".join(
        char for char in cleaned if unicodedata.category(char)[0] in "LM" and not _is_accent(char)
    )
