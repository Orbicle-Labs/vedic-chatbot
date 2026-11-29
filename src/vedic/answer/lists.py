"""The list route (D-54, D-58, D-59): the mantras of a deity, a seer or a metre, or where a
word occurs, answered by code from the library's tables, with no model.

    request = parse_list_request(text)                      # B: a list? of which kind?
    rows = mantras_listed(kind, text + its Devanagari, scope)  # A: the stored names and IDs
    # C: rows mean the route `list`; nothing from either means the normal path

A missed list goes the normal way and is answered by search. A wrong list cannot happen: a
name that is not in the tables gives no rows.

- **D-58:** a main metre gives its family, one row per stored name, the main metre first. Each
  row is shown by its stored name with its own count. The reply never says a variant is the
  same metre. Deity and seer names are exact: one row.
- **D-59:** some Atharvaveda mantras are left out of the deity, seer and metre lists until the
  society answers (session A's reader does that). The reply says so, so it never promises a
  complete list.

Every ID is ordered here by Veda and then by reference, so the order of an answer does not
depend on the reader.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from vedic.answer.references import mantra_references
from vedic.answer.script import roman_sanskrit
from vedic.contracts.models import Reference
from vedic.core.ids import VEDAS, content_hash, parse_mantra_id
from vedic.search.lists import ListKind, ListRequest

FIRST_ROW_SHOWN = 50  # mantras shown for the first (or only) name
OTHER_ROW_SHOWN = 10  # mantras shown for each further name of a metre family
LEFT_OUT_KINDS = frozenset({"deity", "seer", "metre"})  # D-59

# Until session B's parser knows a meaning question ("what does the word X mean"), such a
# question never goes to the list route (#66). It takes the normal path.
_MEANING = re.compile(
    r"\b(mean|means|meaning|meanings|matlab|arth|artha)\b|अर्थ|मतलब|माने", re.IGNORECASE
)


class StoredRow(Protocol):
    """One row of session A's `mantras_listed`: a stored name and its mantras."""

    @property
    def name(self) -> str: ...

    @property
    def mantra_ids(self) -> Sequence[str]: ...


ListParser = Callable[[str], ListRequest | None]  # session B's parse_list_request
RowsLookup = Callable[[ListKind, str], Sequence[StoredRow]]  # session A's, scope bound


class ListRow(BaseModel):
    """One stored name and its mantras, in Veda and reference order."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    mantra_ids: tuple[str, ...]


class Listing(BaseModel):
    """What a list question asks for, as code found it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ListKind
    rows: tuple[ListRow, ...]

    @property
    def name(self) -> str:
        return self.rows[0].name

    def ids(self) -> list[str]:
        """Every mantra, row by row, each at its first appearance."""
        return list(dict.fromkeys(m for row in self.rows for m in row.mantra_ids))

    @property
    def total(self) -> int:
        return len(self.ids())

    def sha(self) -> str:
        """One hash of the whole list, for session D's exact-v0."""
        return content_hash("\n".join(self.ids()))


ListFinder = Callable[[str], Listing | None]


def no_lists(question: str) -> Listing | None:
    """For tests and for a service without the list readers: no list is ever found."""
    return None


def mantra_order(mantra_id: str) -> tuple[int, tuple[int, ...]]:
    """Veda (rig, sama, yajur, atharva), then the reference's numbers."""
    veda, parts = parse_mantra_id(mantra_id)
    return VEDAS.index(veda), tuple(parts)


def with_devanagari(text: str) -> str:
    """The question with the Devanagari form of its Roman Sanskrit words added, because
    session A matches a word only in Devanagari (#57)."""
    forms = [term.devanagari for term in roman_sanskrit(text)]
    return " ".join([text, *forms])


def asks_meaning(question: str) -> bool:
    return bool(_MEANING.search(question))


def list_finder(parse: ListParser, lookup: RowsLookup) -> ListFinder:
    """Session B's parser and session A's lookup as the understand step's list finder."""

    def find(question: str) -> Listing | None:
        if asks_meaning(question):
            return None
        request = parse(question)
        if request is None:
            return None
        rows = []
        for row in lookup(request.kind, with_devanagari(question)):
            ids = tuple(sorted(dict.fromkeys(row.mantra_ids), key=mantra_order))
            if ids:
                rows.append(ListRow(name=row.name, mantra_ids=ids))
        return Listing(kind=request.kind, rows=tuple(rows)) if rows else None

    return find


def listed_ids(question: str, find: ListFinder) -> list[str] | None:
    """For session D's exact-v0: the mantras the list route answers with, in the order shown,
    or None when the question does not go to the list route."""
    listing = find(question)
    return listing.ids() if listing is not None else None


# What the page shows.


class ShownRow(BaseModel):
    """One stored name with its count and its first mantras."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    count: int
    references: tuple[Reference, ...]


class ShownList(BaseModel):
    """A list answer for the page: the total, then each stored name (D-58)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ListKind
    total: int
    rows: tuple[ShownRow, ...]
    complete: bool  # False where D-59 leaves mantras out until the source is checked


def shown_list(listing: Listing, *, script: str) -> ShownList:
    rows = tuple(
        ShownRow(
            name=row.name,
            count=len(row.mantra_ids),
            references=tuple(
                mantra_references(
                    row.mantra_ids[: FIRST_ROW_SHOWN if number == 0 else OTHER_ROW_SHOWN],
                    script=script,
                )
            ),
        )
        for number, row in enumerate(listing.rows)
    )
    return ShownList(
        kind=listing.kind,
        total=listing.total,
        rows=rows,
        complete=listing.kind not in LEFT_OUT_KINDS,
    )


# The reply's text, by code. {name} is the stored name, {count} and {total} numbers.
# (many, one) for each kind; the Hindi is a draft that the society checks.
_KINDS: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "deity": (
            "The library has {count} mantras whose deity is {name}.",
            "The library has one mantra whose deity is {name}.",
        ),
        "seer": (
            "The library has {count} mantras whose seer is {name}.",
            "The library has one mantra whose seer is {name}.",
        ),
        "metre": (
            "The library has {count} mantras whose metre is {name}.",
            "The library has one mantra whose metre is {name}.",
        ),
        "word": (
            "The word {name} occurs in the pada text of {count} mantras in the library.",
            "The word {name} occurs in the pada text of one mantra in the library.",
        ),
    },
    "hi-Deva": {
        "deity": (
            "पुस्तकालय में {count} मन्त्र हैं जिनके देवता {name} हैं।",
            "पुस्तकालय में एक मन्त्र है जिसके देवता {name} हैं।",
        ),
        "seer": (
            "पुस्तकालय में {count} मन्त्र हैं जिनके ऋषि {name} हैं।",
            "पुस्तकालय में एक मन्त्र है जिसके ऋषि {name} हैं।",
        ),
        "metre": (
            "पुस्तकालय में {count} मन्त्र हैं जिनका छन्द {name} है।",
            "पुस्तकालय में एक मन्त्र है जिसका छन्द {name} है।",
        ),
        "word": (
            "{name} शब्द पुस्तकालय के {count} मन्त्रों के पदपाठ में आता है।",
            "{name} शब्द पुस्तकालय के एक मन्त्र के पदपाठ में आता है।",
        ),
    },
    "hi-Latn": {
        "deity": (
            "Pustakalaya mein {count} mantra hain jinke devata {name} hain.",
            "Pustakalaya mein ek mantra hai jiske devata {name} hain.",
        ),
        "seer": (
            "Pustakalaya mein {count} mantra hain jinke rishi {name} hain.",
            "Pustakalaya mein ek mantra hai jiske rishi {name} hain.",
        ),
        "metre": (
            "Pustakalaya mein {count} mantra hain jinka chhand {name} hai.",
            "Pustakalaya mein ek mantra hai jiska chhand {name} hai.",
        ),
        "word": (
            "{name} shabd pustakalaya ke {count} mantron ke padpaath mein aata hai.",
            "{name} shabd pustakalaya ke ek mantra ke padpaath mein aata hai.",
        ),
    },
}
_MORE: dict[str, dict[str, str]] = {
    "en": {
        "family": (
            "The library has {total} mantras under {names} metre names that contain {name}."
        ),
        "all": "They are listed below.",
        "first": "The first {shown} are listed below.",
        "each": "Each name is listed below with its count and its first mantras.",
        "left_out": "Some Atharvaveda mantras are not in this list until their source is checked.",
    },
    "hi-Deva": {
        "family": "पुस्तकालय में {total} मन्त्र छन्द के {names} ऐसे नामों में हैं जिनमें {name} आता है।",
        "all": "वे नीचे दिए गए हैं।",
        "first": "पहले {shown} नीचे दिए गए हैं।",
        "each": "हर नाम अपनी संख्या और पहले मन्त्रों के साथ नीचे दिया गया है।",
        "left_out": "अथर्ववेद के कुछ मन्त्र स्रोत की जाँच होने तक इस सूची में नहीं हैं।",
    },
    "hi-Latn": {
        "family": (
            "Pustakalaya mein {total} mantra chhand ke {names} aise naamon mein hain "
            "jinmein {name} aata hai."
        ),
        "all": "Ve neeche diye gaye hain.",
        "first": "Pehle {shown} neeche diye gaye hain.",
        "each": "Har naam apni sankhya aur pehle mantron ke saath neeche diya gaya hai.",
        "left_out": (
            "Atharvaveda ke kuchh mantra srot ki jaanch hone tak is soochi mein nahin hain."
        ),
    },
}


def list_text(listing: Listing, *, language: str, script: str) -> str:
    """The reply above the list, in the user's language, built by code."""
    key = ("hi-Latn" if script == "Latn" else "hi-Deva") if language == "hi" else "en"
    more = _MORE[key]
    if len(listing.rows) > 1:  # a metre family (D-58)
        parts = [
            more["family"].format(total=listing.total, names=len(listing.rows), name=listing.name),
            more["each"],
        ]
    else:
        count = listing.total
        many, one = _KINDS[key][listing.kind]
        parts = [(one if count == 1 else many).format(count=count, name=listing.name)]
        parts.append(
            more["all"] if count <= FIRST_ROW_SHOWN else more["first"].format(shown=FIRST_ROW_SHOWN)
        )
    if listing.kind in LEFT_OUT_KINDS:
        parts.append(more["left_out"])
    return " ".join(parts)
