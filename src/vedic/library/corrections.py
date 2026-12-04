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


@dataclass(frozen=True)
class Correction:
    mantra_id: str
    field: Field
    value: str  # the society's cell, as given, moved to its field
    given_column: str  # the column the value stands in in the society's file
    source_record_id: str  # the record of `SOURCE_WORK` that confirms it


@dataclass(frozen=True)
class SuktaDetails:
    """The keys the source's cell names in each place."""

    seer: frozenset[str]
    deity: frozenset[str]
    lists: tuple[tuple[frozenset[int], frozenset[str]], ...]  # numbers, the names after them

    def numbered(self, number: int) -> frozenset[str]:
        """Every key named in a list that holds this mantra number."""
        return frozenset(key for numbers, keys in self.lists if number in numbers for key in keys)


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
    lists: list[tuple[frozenset[int], frozenset[str]]] = []
    numbers: set[int] = set()
    names: list[str] = []
    for token in _words(cell):
        found = _numbers(token)
        if found:
            if names:
                lists.append((frozenset(numbers), _keys(names)))
                numbers, names = set(), []
            numbers |= found
        elif not any(char.isdigit() for char in token):
            names.append(token)
    if names:
        lists.append((frozenset(numbers), _keys(names)))
    return SuktaDetails(_keys(_words(first)), _keys(_words(deity_part)), tuple(lists))


def _confirmed(field: Field, cell: str | None, details: SuktaDetails, number: int) -> bool:
    names = split_names(cell)
    keys = [name_key(name) for name in names]
    if not keys or any(len(key) < MIN_LOOSE_KEY for key in keys):
        return False
    numbered = details.numbered(number)
    if field == "seer":
        return all(key in details.seer for key in keys)
    if field == "deity":
        return all(key in details.deity or key in numbered for key in keys)
    return all(metre_fold(key) in numbered for key in keys)


def corrections(cells: DetailCells, source_cell: str, source_record_id: str) -> list[Correction]:
    """The fields of one left-out mantra that the source's cell confirms, each with the
    society's cell moved to it."""
    order = AS_HEADED if cells.mantra_id in ALSO_LEFT_OUT else ORDER_FOUND
    number = int(cells.mantra_id.rsplit("/", 1)[-1])
    details = sukta_details(source_cell)
    found: list[Correction] = []
    for field in FIELDS:
        stands_in = order[field]
        value = getattr(cells, stands_in)
        if value and _confirmed(field, value, details, number):
            found.append(
                Correction(cells.mantra_id, field, value, GIVEN_COLUMN[stands_in], source_record_id)
            )
    return found
