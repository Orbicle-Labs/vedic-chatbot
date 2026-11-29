"""Cutting a record into passages. Ported from chunk_record in legacy/c2/common/chunk.py, with
the size counted in characters instead of bge-m3 tokens.

A passage is what we search. The rules, with T the target size:

- Break at a column boundary first. A whole column joins the open passage if it has the same
  language and the passage stays within T. A passage below 0.3 T stays open and takes the next
  column's first sentences, if that column has the same language.
- Then break at sentence ends. A sentence longer than T is cut at the last space within T, or
  at the first space after T when there is none, so no word is ever split.
- A last passage below 0.3 T joins the one before if they share a language and fit in 1.3 T.
- A passage never mixes languages. It carries no header.

A passage_id is the hash of the passage text and its record_id. The same text twice in one
record is told apart by its count. So the ID stays the same until the text or its record
changes, and both laptops get the same IDs from the same export.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from vedic.core.ids import content_hash
from vedic.library.records import RecordText
from vedic.library.sentences import sentence_spans

TARGET_CHARS = 500
SMALL = 0.3  # a passage below SMALL x target is small
TAIL_MAX = 1.3  # a small last passage may join the one before up to TAIL_MAX x target


@dataclass(frozen=True)
class PassageCut:
    passage_id: str
    start: int  # position in the record text
    end: int
    text: str  # always record_text[start:end]
    sections: tuple[str, ...]  # the columns it covers, in order
    lang: str


@dataclass
class _Open:
    start: int
    end: int
    lang: str
    columns: list[str] = field(default_factory=list)


def _cut_point(text: str, start: int, end: int, target: int) -> int:
    """Where to cut a sentence [start, end) that is longer than target: at a space."""
    limit = start + target
    for index in range(limit, start, -1):
        if text[index].isspace():
            return index
    for index in range(limit + 1, end):
        if text[index].isspace():
            return index
    return end


def _units(text: str, start: int, end: int, target: int) -> list[tuple[int, int]]:
    """The sentences inside [start, end). A sentence longer than target is cut at spaces."""
    units: list[tuple[int, int]] = []
    for a, b in sentence_spans(text[start:end]):
        a, b = a + start, b + start
        if b - a <= target:
            units.append((a, b))
            continue
        s = a
        while s < b:
            e = b if b - s <= target else _cut_point(text, s, b, target)
            units.append((s, e))
            s = e
            while s < b and text[s].isspace():
                s += 1
    return units


def _cut_spans(record: RecordText, target: int = TARGET_CHARS) -> list[_Open]:
    """The passage spans of a record, in order."""
    text = record.text
    small = SMALL * target
    done: list[_Open] = []
    current: _Open | None = None
    for section in record.sections:
        column, lang, a, b = section.column, section.lang, section.start, section.end
        if current and current.lang == lang and b - current.start <= target:
            current.end = b  # the whole column fits
            current.columns.append(column)
            continue
        if current and (current.lang != lang or current.end - current.start >= small):
            done.append(current)  # break at the column boundary
            current = None
        if current is None and b - a <= target:
            current = _Open(a, b, lang, [column])
            continue
        for ua, ub in _units(text, a, b, target):  # then at sentence ends
            if current is None:
                current = _Open(ua, ub, lang, [column])
            elif ub - current.start <= target:
                current.end = ub
                if current.columns[-1] != column:
                    current.columns.append(column)
            else:
                done.append(current)
                current = _Open(ua, ub, lang, [column])
    if current:
        done.append(current)
    if len(done) >= 2:
        last, before = done[-1], done[-2]
        if (
            last.lang == before.lang
            and last.end - last.start < small
            and last.end - before.start <= TAIL_MAX * target
        ):
            done.pop()
            before.end = last.end
            before.columns += [column for column in last.columns if column != before.columns[-1]]
    return done


def passage_id(record_id: str, text: str, count: int = 1) -> str:
    """20 hex characters. count is 2, 3 ... when the same text recurs in one record."""
    if count == 1:
        return content_hash(text, record_id)
    return content_hash(text, record_id, str(count))


def cut_passages(
    record_id: str, record: RecordText, target: int = TARGET_CHARS
) -> list[PassageCut]:
    """The passages of one record, with their IDs. The same input always gives the same output."""
    seen: Counter[str] = Counter()
    passages: list[PassageCut] = []
    for span in _cut_spans(record, target):
        text = record.text[span.start : span.end]
        seen[text] += 1
        passages.append(
            PassageCut(
                passage_id=passage_id(record_id, text, seen[text]),
                start=span.start,
                end=span.end,
                text=text,
                sections=tuple(span.columns),
                lang=span.lang,
            )
        )
    return passages
