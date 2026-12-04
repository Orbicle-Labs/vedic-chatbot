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
spaces at its ends, and stops at the sign that ends its sentence (below). Every entry keeps its
place in the record text, so a meaning shown to a reader is always the record's own text
(rule 6). An entry also says whether its word is a pada form of the mantra, the check code can
make. Whether the meanings are right is checked on a sample: 300 entries per profile, at least
95 % right (the "done when" of A2.2), marked by a second model since D-70 (#283 point 3, #105).

The standard rules, every profile but Subodh's two (#105, the lead tab's marks of 4 Dec):
- A word may hold a zero-width joiner or non-joiner.
- In "paren" a round bracket of two or three words joined by commas is one word, a prefix or a
  negation written apart from its verb, when one of its words is a pada form of the mantra; a
  bracket of words that are not is an explanation inside a meaning. In "paren_equals" the equals
  sign marks such a bracket, and a bracketed word may also hold a hyphen.
- In "dash" the Devanagari words before one dash, joined by commas, spaces or a plus sign, are
  one word (#105, dayalmuni-rig-gu row 181). A minus sign may stand for the dash. A pada form of
  the mantra, a dash with no space and the next word are one word too (#105, dayalmuni-atharva-gu
  rows 87, 128, 148 and 244); after a word that is not a pada form, such a dash ends a word with
  no meaning, and the next word stands alone.
- A meaning ends at the sign that ends its sentence. A danda, an exclamation mark, and in a
  column whose language ends a sentence with one (Marathi, Gujarati) a full stop end it when more
  words or a number follow; a verse mark with its number ends it when more words follow. A gloss
  in square brackets right after an exclamation mark still belongs to the word, so the meaning
  ends after it. A sign inside round or square brackets ends nothing. The sign stays with the
  meaning; the commentator's notes after it are no meaning.

In every profile, Subodh's two included, an entry whose meaning holds no letter, only signs and
numbers, explains nothing and is left out (#105, dayanand-rig-sa rows 63, 141 and 235).

A profile may also take one rule of its own. With `bracket_notes` (vedkumar-yajur-mr, #105), the
commentator's notes in round brackets make no entry and stay inside the meaning before them:
- a bracket of words with a space and no comma, none of them a pada form of the mantra;
- a bracket of one word that is no pada form and ends in a Marathi case ending or postposition;
- a bracket of one word that is no pada form and has no meaning of its own, the next bracket or
  the cell's end coming at once, unless it ends in a visarga or a virama as a Sanskrit word does.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from vedic.library.lists import word_key

Format = Literal["paren_equals", "paren", "dash"]

_DEVANAGARI = r"ऀ-ॿ᳐-᳿꣠-ꣿ"
_DASHES = re.escape("-‐–—−")  # a hyphen, the dashes and a minus sign
_WORD = _DEVANAGARI + "‌‍"  # the zero-width non-joiner and joiner inside a word
# A word in brackets: Devanagari letters, marks, the avagraha, a colon for the visarga and spaces,
# up to 60 characters. Brackets around anything else (a note, an English gloss) are no word.
_BRACKET_WORD = rf"\(([{_WORD}:\s]{{1,60}})\)"
_HYPHEN_WORD = rf"\(([{_WORD}:\s\-]{{1,60}})\)"
# Two or three words joined by commas in one bracket: the first group of the pattern.
_COMMA_WORD = rf"\(([{_WORD}:]+(?:\s*,\s*[{_WORD}:]+){{1,2}})\)"
_PATTERNS: dict[Format, re.Pattern[str]] = {
    "paren_equals": re.compile(rf"(?:{_COMMA_WORD}|{_HYPHEN_WORD})\s*=\s*"),
    "paren": re.compile(rf"(?:{_COMMA_WORD}|{_BRACKET_WORD})\s*"),
    "dash": re.compile(rf"([{_WORD}]+(?:[\s,+]+[{_WORD}]+)*)\s*[{_DASHES}]\s*"),
}
_PARTS = re.compile(rf"[\s,+{_DASHES}]+")
_SENTENCE_SIGNS = "।!"
_FULL_STOP = "."
_VERSE_MARK = re.compile(r"॥\s*[0-9०-९]+\s*॥")
_GLOSSES = re.compile(r"(?:\s*\[[^\[\]]*\])+")  # square-bracketed glosses, one after another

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

# The Marathi case endings and postpositions of a one-word note (#105, vedkumar-yajur-mr), in
# Latin letters: -pramane, -pasun, -dvare, -sathi, -madhye, -madhe, -kade, -til, -tun, -hun,
# -chya; -la after a long a, i or u; -na and -ni after an anusvara; -cha, -chi, -che and -shi
# after a long a, a long i or an anusvara; -t after a long a and an anusvara. Not -ne after a
# long a or i: a Sanskrit participle or dual ends the same way.
_MARATHI_ENDING = re.compile(
    "(?:प्रमाणे|पासून|द्वारे|साठी|मध्ये|मधे|कडे|तील|तून|हून|च्या|[ाीू]ला|ं(?:ना|नी)|[ाीं](?:चा|ची|चे|शी)|ांत)$"
)
_SANSKRIT_END = ("ः", "्")  # a visarga or a virama ends the word


@dataclass(frozen=True)
class Profile:
    name: str  # a short name, which every entry carries
    work_id: str
    column: str
    format: Format
    rules: BracketRules = "standard"
    full_stop: bool = False  # the column's language ends a sentence with a full stop
    bracket_notes: bool = False  # the commentator's notes in brackets (#105), as above


@dataclass(frozen=True)
class Entry:
    word: str  # exactly as written in the cell: text[word_start:word_end]
    word_start: int  # places in the text given to `parse`
    word_end: int
    meaning_start: int
    meaning_end: int


@dataclass(frozen=True)
class _Marker:
    start: int  # the meaning before ends here
    word_start: int
    word_end: int
    end: int  # the meaning starts here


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


def _parts(word: str) -> list[str]:
    """The words of an entry's word: split at spaces, at the commas of a comma bracket or a
    dash group, at a plus sign and at a hyphen or dash that joins two words."""
    return [part for part in _PARTS.split(word) if part]


def _marker(mark: re.Match[str]) -> _Marker:
    word_start, word_end = _word_span(mark)
    return _Marker(mark.start(), word_start, word_end, mark.end())


def _join_dashed(text: str, marks: list[_Marker], pada_keys: frozenset[str]) -> list[_Marker]:
    """In "dash": a word whose last part is a pada form, one dash with no space, and the next
    word are one word (#105). The first word's own marker held no meaning."""
    joined: list[_Marker] = []
    for mark in marks:
        before = joined[-1] if joined else None
        if (
            before is not None
            and re.fullmatch(f"[{_DASHES}]", text[before.word_end : mark.word_start])
            and word_key(_parts(text[before.word_start : before.word_end])[-1]) in pada_keys
        ):
            joined[-1] = _Marker(before.start, before.word_start, mark.word_end, mark.end)
        else:
            joined.append(mark)
    return joined


def _one_word(word: str, pada_keys: frozenset[str]) -> bool:
    """A bracket of one word that is no pada form."""
    plain = word.strip()
    return bool(plain) and not re.search(r"[\s,]", plain) and not is_pada_word(plain, pada_keys)


def _a_note(word: str, pada_keys: frozenset[str]) -> bool:
    """A bracket of words with a space and no comma, none of them a pada form, or of one word
    that is no pada form and ends in a Marathi case ending or postposition (#105)."""
    plain = word.strip()
    if " " in plain and "," not in plain:
        return not any(word_key(part) in pada_keys for part in _parts(plain))
    return _one_word(plain, pada_keys) and bool(_MARATHI_ENDING.search(word_key(plain)))


def _bare_notes(text: str, marks: list[_Marker], pada_keys: frozenset[str]) -> list[_Marker]:
    """Without the brackets of one word, no pada form, that have no meaning of their own: the
    next bracket or the cell's end comes at once (#105). One that ends as a Sanskrit word does
    stays."""
    kept = []
    for i, mark in enumerate(marks):
        end = marks[i + 1].start if i + 1 < len(marks) else len(text)
        word = text[mark.word_start : mark.word_end]
        if (
            _one_word(word, pada_keys)
            and not word_key(word.strip()).endswith(_SANSKRIT_END)
            and _no_letter(text[mark.end : end])
        ):
            continue
        kept.append(mark)
    return kept


def _markers(
    text: str,
    fmt: Format,
    rules: BracketRules,
    pada_keys: frozenset[str],
    bracket_notes: bool = False,
) -> list[_Marker]:
    if rules == "subodh" and fmt == "paren":
        return [
            _marker(mark)
            for mark in _SUBODH_WORD.finditer(text)
            if len(text[slice(*_word_span(mark))].split()) <= NOTE_WORDS
        ]
    marks = []
    for mark in _PATTERNS[fmt].finditer(text):
        if (
            fmt == "paren"
            and mark.group(1) is not None
            and not any(word_key(part) in pada_keys for part in _parts(mark.group(1)))
        ):
            continue  # an explanation in the commentary's words, not a word of the mantra
        if bracket_notes and fmt == "paren" and _a_note(mark.group(2) or "", pada_keys):
            continue  # the commentator's note inside a meaning
        marks.append(_marker(mark))
    if fmt == "dash":
        return _join_dashed(text, marks, pada_keys)
    return _bare_notes(text, marks, pada_keys) if bracket_notes and fmt == "paren" else marks


def _no_letter(text: str) -> bool:
    return not any(unicodedata.category(char)[0] == "L" for char in text)


def _sentence_end(text: str, start: int, end: int, full_stop: bool) -> int:
    """Where a meaning that runs from `start` to `end` ends: after the first sign outside
    brackets that ends its sentence and that more words or a number follow (#105)."""
    signs = _SENTENCE_SIGNS + (_FULL_STOP if full_stop else "")
    depth = 0  # inside round or square brackets
    for i in range(start, end):
        char = text[i]
        if char in "([":
            depth += 1
        elif char in ")]":
            depth = max(0, depth - 1)
        elif depth:
            continue
        elif char == "॥":
            verse = _VERSE_MARK.match(text, i, end)
            stop = verse.end() if verse else i + 1
            if not _no_letter(text[stop:end]):
                return stop
        elif char in signs:
            stop = i + 1
            if char == "!":  # the word's own gloss after a vocative stays with it
                gloss = _GLOSSES.match(text, stop, end)
                stop = gloss.end() if gloss else stop
            if any(unicodedata.category(c)[0] in "LN" for c in text[stop:end]):
                return stop
    return end


def parse(
    text: str,
    fmt: Format,
    rules: BracketRules = "standard",
    *,
    pada_keys: frozenset[str] = frozenset(),
    full_stop: bool = False,
    bracket_notes: bool = False,
) -> list[Entry]:
    """The entries of one cell, in order. A meaning runs to the next word's marker, or under
    the standard rules to the end of its sentence. An entry whose word is empty, or whose
    meaning holds no letter, is left out. `rules` "subodh" adds the bracket rules of Subodh's
    columns (#105) to the format "paren". `pada_keys` are the keys of the mantra's pada forms,
    which decide a comma bracket in "paren"; `full_stop` and `bracket_notes` are the
    profile's."""
    marks = _markers(text, fmt, rules, pada_keys, bracket_notes)
    entries: list[Entry] = []
    for i, mark in enumerate(marks):
        word_start, word_end = _trim(text, mark.word_start, mark.word_end)
        next_mark = marks[i + 1].start if i + 1 < len(marks) else len(text)
        start, end = _trim(text, mark.end, next_mark)
        if rules == "subodh":
            tail = _SUPPLIED_TAIL.search(text, start, end)
            if tail is not None:
                end = tail.start() + 1  # the comma or danda stays with the meaning
        else:
            start, end = _trim(text, start, _sentence_end(text, start, end, full_stop))
        if word_end > word_start and not _no_letter(text[start:end]):
            entries.append(Entry(text[word_start:word_end], word_start, word_end, start, end))
    return entries


def entry_key(word: str) -> str:
    """The key a word is matched on: without accents, avagraha and joiners, a colon read as
    the visarga, spaces and the commas of a comma bracket collapsed."""
    return " ".join(word_key(part) for part in _parts(word))


def is_pada_word(word: str, pada_keys: frozenset[str]) -> bool:
    """True when every word of the entry is a pada form of the mantra."""
    parts = _parts(word)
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
    Profile(
        "dayalmuni-rig-gu",
        "RigvedaBhashyaVaidyaDayalmuniAryaGujarati",
        "पदार्थ",
        "dash",
        full_stop=True,
    ),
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
    Profile(
        "vedkumar-yajur-mr",
        "YajurVedBhashyaPtVedkumarVedalankarMarathi",
        "शब्दार्थ",
        "paren",
        full_stop=True,
        bracket_notes=True,
    ),
    Profile(
        "subodh-rig-mds",
        "RigvedabhashyamSubodhBhashyaDrKrishnakantVaidikShastriHindi",
        "पदार्थान्वयः(म.द.स.)",
        "paren",
        "subodh",
    ),
    Profile(
        "dayalmuni-atharva-gu",
        "AtharvavedaBhashyaVaidyaDayalmuniAryaGujarati",
        "पदार्थ",
        "dash",
        full_stop=True,
    ),
)
