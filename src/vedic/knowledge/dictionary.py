"""The word-meaning dictionary (task A2.2): word and meaning pairs, parsed by rules from the
word-meaning columns of the commentaries. No model.

One parser profile per work and column. A profile names one of three formats seen in the
export:

    paren_equals   (कखगा) = meaning (चछजा) = meaning ...         Harisharan Siddhantalankar
    paren          (कखगा) meaning (चछजा) meaning ...             after Swami Dayanand
    dash           कखगा-meaning चछजा-meaning ...                 Devanagari words, the meaning in
                                                                 another script (Gujarati)

(The words above are invented syllables, as in the tests: no mantra text in Git, rule 1.)

A meaning runs from the end of its word's marker to the start of the next word, without the
spaces at its ends. Every entry keeps its place in the record text, so a meaning shown to a
reader is always the record's own text (rule 6). An entry also says whether its word is a pada
form of the mantra, the check code can make. Whether the meanings are right is checked on a
sample: 300 entries per profile, at least 95 % right (the "done when" of A2.2), marked by a
second model since D-70 (#283 point 3, #105).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from vedic.library.lists import word_key

Format = Literal["paren_equals", "paren", "dash"]

_DEVANAGARI = r"ऀ-ॿ᳐-᳿꣠-ꣿ"
# A word in brackets: Devanagari letters, marks, the avagraha, a colon for the visarga and spaces,
# up to 60 characters. Brackets around anything else (a note, an English gloss) are no word.
_BRACKET_WORD = rf"\(([{_DEVANAGARI}:\s]{{1,60}})\)"
_PATTERNS: dict[Format, re.Pattern[str]] = {
    "paren_equals": re.compile(_BRACKET_WORD + r"\s*=\s*"),
    "paren": re.compile(_BRACKET_WORD + r"\s*"),
    "dash": re.compile(rf"([{_DEVANAGARI}]+)\s*[-‐–—]\s*"),
}

# Subodh's two columns (#105, the lead tab's marks of 4 Dec). A word may also stand in round
# brackets with a plus sign that joins its parts, or in curly brackets, which may hold round
# ones and a hyphen. A bracket of more than `NOTE_WORDS` words is a note inside a meaning, not a
# word. A meaning closed by a comma or a danda ends there, even when a supplied word in square
# brackets follows before the next word: the supplied word belongs to the next pair's sentence.
BracketRules = Literal["standard", "subodh"]
NOTE_WORDS = 2
_SUBODH_WORD = re.compile(
    rf"(?:\(([{_DEVANAGARI}:\s+]{{1,60}})\)|\{{([{_DEVANAGARI}:\s+\-()]{{1,60}})\}})\s*"
)
_SUPPLIED_TAIL = re.compile(r"[,।]\s*\[[^\[\]]*\]$")


@dataclass(frozen=True)
class Profile:
    name: str  # a short name, which every entry carries
    work_id: str
    column: str
    format: Format
    rules: BracketRules = "standard"


@dataclass(frozen=True)
class Entry:
    word: str  # exactly as written in the cell: text[word_start:word_end]
    word_start: int  # places in the text given to `parse`
    word_end: int
    meaning_start: int
    meaning_end: int


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _word_span(mark: re.Match[str]) -> tuple[int, int]:
    """The place of the word in a marker: the first group that matched."""
    group = 1 if mark.group(1) is not None else 2
    return mark.start(group), mark.end(group)


def _markers(text: str, fmt: Format, rules: BracketRules) -> list[re.Match[str]]:
    if rules == "standard" or fmt != "paren":
        return list(_PATTERNS[fmt].finditer(text))
    return [
        mark
        for mark in _SUBODH_WORD.finditer(text)
        if len(text[slice(*_word_span(mark))].split()) <= NOTE_WORDS
    ]


def parse(text: str, fmt: Format, rules: BracketRules = "standard") -> list[Entry]:
    """The entries of one cell, in order. A meaning runs to the next word's marker. An entry
    whose word or meaning is empty is left out. `rules` "subodh" adds the bracket rules of
    Subodh's columns (#105) to the format "paren"."""
    marks = _markers(text, fmt, rules)
    entries: list[Entry] = []
    for i, mark in enumerate(marks):
        word_start, word_end = _trim(text, *_word_span(mark))
        next_mark = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        start, end = _trim(text, mark.end(), next_mark)
        tail = _SUPPLIED_TAIL.search(text, start, end) if rules == "subodh" else None
        if tail is not None:
            end = tail.start() + 1  # the comma or danda stays with the meaning
        if word_end > word_start and end > start:
            entries.append(Entry(text[word_start:word_end], word_start, word_end, start, end))
    return entries


def entry_key(word: str) -> str:
    """The key a word is matched on: without accents, avagraha and joiners, a colon read as
    the visarga, spaces collapsed."""
    return " ".join(word_key(part) for part in word.split())


def is_pada_word(word: str, pada_keys: frozenset[str]) -> bool:
    """True when every word of the entry is a pada form of the mantra."""
    parts = word.split()
    return bool(parts) and all(word_key(part) in pada_keys for part in parts)


# The five largest works first (A2.2), by the size of their word-meaning column. Session X
# adds the profiles after these, as task X5.1, by guest work in this file.
PROFILES: tuple[Profile, ...] = (
    Profile(
        "harisharan-rig", "RigvedaBhashyaHarisharanSiddhantalankarHindi", "पदार्थ", "paren_equals"
    ),
    Profile(
        "harisharan-atharva",
        "AtharvavedaBhashyamHarisharanSiddhantalankarHindi",
        "पदार्थ",
        "paren_equals",
    ),
    Profile("dayalmuni-rig-gu", "RigvedaBhashyaVaidyaDayalmuniAryaGujarati", "पदार्थ", "dash"),
    Profile(
        "harisharan-yajur",
        "YajurVedaBhashyamHarisharanSiddhantalankarHindi",
        "पदार्थ",
        "paren_equals",
    ),
    Profile(
        "dayanand-rig-hi",
        "RigvedaBhashyaBasedontheSanskritcommentaryofSwamiDayanandSaraswatiHindi",
        "पदार्थ",
        "paren",
    ),
    # Task X5.1, session X for session A (#103): the next largest word-meaning columns. Subodh's
    # work has two, each with its own profile: the profile is in the key since migration 0006.
    Profile(
        "subodh-rig-hi",
        "RigvedabhashyamSubodhBhashyaDrKrishnakantVaidikShastriHindi",
        "पदार्थ",
        "paren",
        "subodh",
    ),
    Profile("dayanand-rig-sa", "RigvedaBhashyamSwamiDayanandSaraswatiSanskrit", "पदार्थः", "paren"),
    Profile(
        "harisharan-sama", "SamvedaBhashyamHarisharanSiddhantalankarHindi", "पदार्थ", "paren_equals"
    ),
    Profile(
        "kshemkaran-atharva-hi",
        "AtharvavedaBhashyaPanditKshemkaranDasTrivediHindi",
        "पदार्थ",
        "paren",
    ),
    Profile("vedkumar-yajur-mr", "YajurVedBhashyaPtVedkumarVedalankarMarathi", "शब्दार्थ", "paren"),
    Profile(
        "subodh-rig-mds",
        "RigvedabhashyamSubodhBhashyaDrKrishnakantVaidikShastriHindi",
        "पदार्थान्वयः(म.द.स.)",
        "paren",
        "subodh",
    ),
    Profile(
        "dayalmuni-atharva-gu", "AtharvavedaBhashyaVaidyaDayalmuniAryaGujarati", "पदार्थ", "dash"
    ),
)
