"""D-70 on the Atharvaveda block (#283 point 1): the seer, deity and metre cells of the 776
left-out mantras (D-66), corrected field by field where a second source confirms them.

The society's rule (D-70): what we have checked and found wrong, and hold a source to correct,
we correct; what we cannot correct, we do not use. The source is Pt. Jaydev Sharma's Hindi
Atharvaveda bhashya, the only Atharvaveda work with these details for kands 14 to 19 (#224).
It states them once per sukta, in one cell: the seer, then the deity, then lists of mantra
numbers, each list followed by its metre.

A field is confirmed when every name in the society's cell for it is named in its place in the
source's cell: a seer in the cell's first segment, before the first danda; a deity after it
and before the first number, or in a list that holds the mantra's number; a metre in a list
that holds the mantra's number. Names match by the loose key of the lists (`name_key`), metres
also across their sandhi spellings (`metre_fold`). Only an exact key confirms; a name found in
part never does. No model reads anything.

A seer or a deity is a name of its own only where the source writes it so: in a run of words
between separators, numbers and the words that say what a name is (ऋषिः, देवता), every other
word must be a known name of the same kind, as in a list written without commas. A run that holds
another word may be a longer name, so it confirms nothing until a person has read it (A3.2,
4 Dec). The known names are the stored names of the mantras outside the left-out ones. Where a
person has read the source and the lead has said that its run names the society's names and
no other, `READ_BY_A_PERSON` names the field and the mantras, and the place alone confirms.

The order of the cells (#224): in the block, the seer stands in the `Chhanda` cell, the deity in
the `Rishi` cell and the metre in the `Devata` cell. 19/71/1 reads as headed. A mantra whose
cells stand in yet another order simply confirms nothing and stays out.

A corrected value is the society's own cell, moved to its field, so a list shows the library's
own spelling. The given cells stay as they are in `lib.mantras`; a correction is computed from
them and from the source's stored record each time the lists are built, and names that record.
Only the lists use it (D-54): the cards and the sets of the 776 are written without the three
cells, as before (D-68).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from vedic.library.lists import MIN_LOOSE_KEY, metre_fold, name_key, split_names
from vedic.library.shifted import ALSO_LEFT_OUT, DetailCells

SOURCE_WORK = "AtharvavedaSanhitaBhashaBhashyaPtJaydevSharmaHindi"
Field = Literal["seer", "deity", "metre"]
FIELDS: tuple[Field, ...] = ("seer", "deity", "metre")
# Where each field stands among the given cells (DetailCells is read as headed: seer = Rishi,
# deity = Devata, metre = Chhanda).
ORDER_FOUND: dict[Field, Field] = {"seer": "metre", "deity": "seer", "metre": "deity"}
AS_HEADED: dict[Field, Field] = {"seer": "seer", "deity": "deity", "metre": "metre"}
GIVEN_COLUMN: dict[Field, str] = {"seer": "Rishi", "deity": "Devata", "metre": "Chhanda"}

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUMBER = re.compile(r"^(\d+)(?:[-–](\d+))?$")
_DANDA = re.compile(r"[।॥]")
_FIRST_DIGIT = re.compile(r"[0-9०-९]")
_LONGEST_NAME = 4  # words; the longest seer, deity or metre name in the source has 4
_MAX_RANGE = 200
_SEPARATORS = re.compile(r"[।॥,;()\[\]{}]")
# The words after a name that say what it is: no part of the name.
_LABELS = frozenset(name_key(word) for word in ("ऋषिः", "ऋषिका", "देवता", "देवताः", "छन्दः"))
KnownWords = Mapping[Field, frozenset[str]]
# The fields of a sukta's mantras whose run in the source a person has read, and the lead has
# said names the society's names only (#283).
READ_BY_A_PERSON: dict[tuple[str, Field], range] = {
    # The lead, 4 Dec: the extra words of the deity's sentence say "and many", no third name.
    ("atharva/18/4", "deity"): range(1, 81),
}


@dataclass(frozen=True)
class Correction:
    mantra_id: str
    field: Field
    value: str  # the society's cell, as given, moved to its field
    given_column: str  # the column the value stands in in the society's file
    source_record_id: str  # the record of `SOURCE_WORK` that confirms it


Runs = tuple[tuple[str, ...], ...]  # runs of name words, as word keys


@dataclass(frozen=True)
class NumberedList:
    numbers: frozenset[int]
    keys: frozenset[str]  # the keys of the names after the numbers
    runs: Runs = ()


@dataclass(frozen=True)
class SuktaDetails:
    """The keys the source's cell names in each place."""

    seer: frozenset[str]
    deity: frozenset[str]
    lists: tuple[NumberedList, ...]
    seer_runs: Runs = ()
    deity_runs: Runs = ()

    def numbered(self, number: int) -> frozenset[str]:
        """Every key named in a list that holds this mantra number."""
        return frozenset(
            key for found in self.lists if number in found.numbers for key in found.keys
        )

    def numbered_runs(self, number: int) -> Runs:
        """The runs of name words in the lists that hold this mantra number."""
        return tuple(run for found in self.lists if number in found.numbers for run in found.runs)


def _words(text: str) -> list[str]:
    """Runs of letters, marks, digits and hyphens; digits as ASCII."""
    kept = "".join(
        char if unicodedata.category(char)[0] in "LMN" or char in "-–" else " "
        for char in text.translate(_DIGITS)
    )
    return kept.split()


def _keys(words: list[str]) -> frozenset[str]:
    """The keys of every run of up to `_LONGEST_NAME` words, as plain and as metre keys."""
    keys: set[str] = set()
    for i in range(len(words)):
        for j in range(i + 1, min(len(words), i + _LONGEST_NAME) + 1):
            key = name_key(" ".join(words[i:j]))
            if len(key) >= MIN_LOOSE_KEY:
                keys |= {key, metre_fold(key)}
    return frozenset(keys)


def _word_keys(text: str) -> tuple[str, ...]:
    return tuple(key for key in (name_key(word) for word in _words(text)) if key)


def _runs(text: str) -> Runs:
    """The runs of name words in a text, as word keys: the words between separators, numbers
    and labels."""
    return tuple(run for piece in _SEPARATORS.split(text) for run in _piece_runs(_words(piece)))


def _piece_runs(tokens: list[str]) -> list[tuple[str, ...]]:
    runs: list[tuple[str, ...]] = []
    run: list[str] = []
    for token in tokens:
        key = "" if any(char.isdigit() for char in token) else name_key(token)
        if key and key not in _LABELS:
            run.append(key)
            continue
        if run:
            runs.append(tuple(run))
        run = []
    if run:
        runs.append(tuple(run))
    return runs


def known_words(cells: Iterable[DetailCells]) -> dict[Field, frozenset[str]]:
    """The word keys of every seer and deity name in the given cells, read as headed. Give it
    the mantras outside the left-out ones, whose cells stand where their headers say."""
    words: dict[Field, set[str]] = {field: set() for field in FIELDS}
    for cells_of_one in cells:
        for field in ("seer", "deity"):
            for name in split_names(getattr(cells_of_one, field)):
                words[field].update(_word_keys(name))
    return {field: frozenset(found) for field, found in words.items()}


def _a_name_of_its_own(name: str, runs: Runs, known: frozenset[str]) -> bool:
    """True when one of the runs holds the name and besides it only known names of its kind."""
    words = _word_keys(name)
    return bool(words) and any(
        set(run[:i] + run[i + len(words) :]) <= known
        for run in runs
        for i in range(len(run) - len(words) + 1)
        if run[i : i + len(words)] == words
    )


def _numbers(token: str) -> set[int]:
    match = _NUMBER.match(token)
    if match is None:
        return set()
    low = int(match.group(1))
    high = int(match.group(2) or low)
    return set(range(low, high + 1)) if 0 <= high - low <= _MAX_RANGE else {low, high}


def sukta_details(cell: str) -> SuktaDetails:
    """Read the source's details cell of one sukta."""
    first = _DANDA.split(cell, maxsplit=1)[0]
    before_number = _FIRST_DIGIT.split(cell, maxsplit=1)[0]
    deity_part = before_number[len(first) :] if before_number.startswith(first) else ""
    lists: list[NumberedList] = []
    numbers: set[int] = set()
    names: list[str] = []
    pieces: list[list[str]] = []  # the list's names, split where a separator stands
    for piece in _SEPARATORS.split(cell):
        pieces.append([])
        for token in _words(piece):
            found = _numbers(token)
            if found:
                if names:
                    runs = tuple(run for part in pieces for run in _piece_runs(part))
                    lists.append(NumberedList(frozenset(numbers), _keys(names), runs))
                    numbers, names, pieces = set(), [], [[]]
                numbers |= found
            elif not any(char.isdigit() for char in token):
                names.append(token)
                pieces[-1].append(token)
            else:
                pieces.append([])  # a token with digits but no number ends a run
    if names:
        runs = tuple(run for part in pieces for run in _piece_runs(part))
        lists.append(NumberedList(frozenset(numbers), _keys(names), runs))
    return SuktaDetails(
        _keys(_words(first)),
        _keys(_words(deity_part)),
        tuple(lists),
        _runs(first),
        _runs(deity_part),
    )


def _confirmed(
    field: Field,
    cell: str | None,
    details: SuktaDetails,
    number: int,
    known: KnownWords,
    read: bool = False,
) -> bool:
    names = split_names(cell)
    keys = [name_key(name) for name in names]
    if not keys or any(len(key) < MIN_LOOSE_KEY for key in keys):
        return False
    numbered = details.numbered(number)
    if field == "metre":
        return all(metre_fold(key) in numbered for key in keys)

    def own(name: str, runs: Runs) -> bool:
        return read or _a_name_of_its_own(name, runs, known[field])

    if field == "seer":
        return all(
            key in details.seer and own(name, details.seer_runs)
            for name, key in zip(names, keys, strict=True)
        )
    in_lists = details.numbered_runs(number)
    return all(
        (key in details.deity and own(name, details.deity_runs))
        or (key in numbered and own(name, in_lists))
        for name, key in zip(names, keys, strict=True)
    )


def _read_by_a_person(mantra_id: str, field: Field) -> bool:
    sukta, number = mantra_id.rsplit("/", 1)
    return int(number) in READ_BY_A_PERSON.get((sukta, field), range(0))


def corrections(
    cells: DetailCells, source_cell: str, source_record_id: str, known: KnownWords
) -> list[Correction]:
    """The fields of one left-out mantra that the source's cell confirms, each with the
    society's cell moved to it. `known` holds the word keys of the stored names outside the
    left-out mantras (`known_words`)."""
    order = AS_HEADED if cells.mantra_id in ALSO_LEFT_OUT else ORDER_FOUND
    number = int(cells.mantra_id.rsplit("/", 1)[-1])
    details = sukta_details(source_cell)
    found: list[Correction] = []
    for field in FIELDS:
        stands_in = order[field]
        value = getattr(cells, stands_in)
        read = _read_by_a_person(cells.mantra_id, field)
        if value and _confirmed(field, value, details, number, known, read):
            found.append(
                Correction(cells.mantra_id, field, value, GIVEN_COLUMN[stands_in], source_record_id)
            )
    return found
