"""Mantra references written in a question, in the styles people use.

    "RV 1.1.1", "Rigveda 1/1/1", "ऋग्वेद १.१.१", "rig veda mandal 1 sukta 1 mantra 1",
    "Yajurveda 40.1", "atharva 8.10.4.15", "samaveda 1245", "1.164.46"

A reference that names its Veda and exists is resolved. One that names its Veda but does
not exist is reported as missing. Bare numbers such as "1.1.1" are resolved when exactly one
Veda has that mantra and reported as ambiguous when several do.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from vedic.core.ids import REF_PARTS, VEDAS

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_VEDA_ALIASES: dict[str, tuple[str, ...]] = {
    "rig": ("rigveda", "rig veda", "rigved", "rig-veda", "rgveda", "ṛgveda", "rv", "rik", "rig",
            "ऋग्वेद", "ऋग्वेदः", "ऋग्", "ऋक्", "ऋ०"),
    "sama": ("samaveda", "sama veda", "samved", "sam veda", "sama-veda", "sv", "sama", "sam",
             "सामवेद", "सामवेदः", "साम", "सा०"),
    "yajur": ("yajurveda", "yajur veda", "yajurved", "yajur-veda", "yv", "yajur", "yajus",
              "यजुर्वेद", "यजुर्वेदः", "यजु", "यजुः", "य०"),
    "atharva": ("atharvaveda", "atharva veda", "atharvaved", "atharva-veda", "av", "atharva",
                "atharvan", "अथर्ववेद", "अथर्ववेदः", "अथर्व", "अ०"),
}  # fmt: skip
_STRUCTURE_WORDS = (
    "mandala", "mandal", "sukta", "sukt", "suktam", "mantra", "mantr", "richa", "adhyaya",
    "adhyay", "kanda", "kand", "paryaya", "verse", "hymn", "book", "chapter", "no",
    "मण्डल", "मंडल", "सूक्त", "मन्त्र", "मंत्र", "ऋचा", "अध्याय", "काण्ड", "कांड", "पर्याय",
)  # fmt: skip

_ALIAS_PATTERN = re.compile(
    r"(?<![\wऀ-ॿ])("
    + "|".join(
        re.escape(alias)
        for alias in sorted((a for aliases in _VEDA_ALIASES.values() for a in aliases), key=len)[
            ::-1
        ]
    )
    + r")(?![a-zऀ-ॿ])",
    re.IGNORECASE,
)
_ALIAS_TO_VEDA = {
    alias.lower(): veda for veda, aliases in _VEDA_ALIASES.items() for alias in aliases
}
_STRUCTURE = re.compile(
    "|".join(re.escape(word) for word in sorted(_STRUCTURE_WORDS, key=len, reverse=True)),
    re.IGNORECASE,
)
_NUMBERS_AFTER_ALIAS = re.compile(r"^[\s.:,\-()]*(\d+(?:[\s.:/,\-]+\d+){0,3})")
_BARE = re.compile(r"(?<![\d.])(\d{1,3}(?:[.:/]\d{1,4}){1,3})(?![\d.]*\d)")


@dataclass(frozen=True, slots=True)
class RefMatch:
    text: str  # the span as written
    mantra_ids: tuple[str, ...]  # one: resolved; several: ambiguous; none: missing
    named_veda: str | None = None

    @property
    def resolved(self) -> bool:
        return len(self.mantra_ids) == 1


def _normalise(question: str) -> str:
    return unicodedata.normalize("NFC", question).translate(_DIGITS)


def find_references(question: str, exists: Callable[[str], bool]) -> list[RefMatch]:
    text = _normalise(question)
    matches: list[RefMatch] = []
    consumed: list[tuple[int, int]] = []

    for alias in _ALIAS_PATTERN.finditer(text):
        veda = _ALIAS_TO_VEDA[alias.group(1).lower()]
        tail = _STRUCTURE.sub(" ", text[alias.end() : alias.end() + 80])
        numbers = _NUMBERS_AFTER_ALIAS.match(tail)
        if not numbers:
            continue
        parts = [int(n) for n in re.findall(r"\d+", numbers.group(1))]
        candidates, used = _fit(veda, parts)
        span_end = alias.end() + _span_length(text[alias.end() :], used)
        consumed.append((alias.start(), span_end))
        found: tuple[str, ...] = next(((m,) for m in candidates if exists(m)), ())
        matches.append(RefMatch(text[alias.start() : span_end].strip(), found, veda))

    for bare in _BARE.finditer(text):
        if any(start <= bare.start() < end for start, end in consumed):
            continue
        parts = [int(n) for n in re.split(r"[.:/]", bare.group(1))]
        found = tuple(
            first
            for veda in VEDAS
            if len(parts) in REF_PARTS[veda]
            for first in [next((m for m in _fit(veda, parts)[0] if exists(m)), None)]
            if first is not None
        )
        if found:
            matches.append(RefMatch(bare.group(1), found))
    return matches


def _fit(veda: str, parts: list[int]) -> tuple[tuple[str, ...], int]:
    """Ids the numbers could mean in this Veda, in order of preference, and how many of the
    numbers they use. Extra trailing numbers are left out. An Atharvaveda reference written
    with three numbers may also be a mantra stored with paryaya 0 (1.16.3 -> 1/16/0/3)."""
    for count in sorted(REF_PARTS[veda], reverse=True):
        if len(parts) >= count:
            head = [str(part) for part in parts[:count]]
            ids = [f"{veda}/{'/'.join(head)}"]
            if veda == "atharva" and count == 3:
                ids.append(f"atharva/{head[0]}/{head[1]}/0/{head[2]}")
            return tuple(ids), count
    return (), len(parts)


def _span_length(tail: str, numbers: int) -> int:
    """How far the numbers of a reference reach after its Veda name."""
    for seen, match in enumerate(re.finditer(r"\d+", tail), start=1):
        if seen == numbers:
            return match.end()
    return 0
