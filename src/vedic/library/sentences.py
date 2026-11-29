"""Sentence ends. Ported unchanged from sentence_spans in legacy/c2/common/text.py.

A sentence ends after a danda or double danda (with an optional verse number such as "॥१॥" or
"। 3 ।"), after ? or !, after a full stop followed by a space (not a list number such as "७."
or "3."), or at a line break.
"""

from __future__ import annotations

import re

_DIGIT = "0-9०-९"  # Latin and Devanagari digits
_SENTENCE_END = re.compile(
    rf"(?:[।॥]+(?:\s*[{_DIGIT}]+\s*[।॥]+)?"
    rf"|[?!]+"
    rf"|(?<![{_DIGIT}])\.(?=\s)"
    rf"|\n+)"
)


def _trimmed(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence, without the spaces around it. Together the spans cover
    every character of the text that is not a space."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        a, b = _trimmed(text, start, match.end())
        if b > a:
            spans.append((a, b))
        start = match.end()
    a, b = _trimmed(text, start, len(text))
    if b > a:
        spans.append((a, b))
    return spans
