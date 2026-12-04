"""The list route (D-54, D-58, D-59): the mantras of a deity, a seer or a metre, or where a
word occurs, answered by code from the library's tables, with no model.

    request = parse_list_request(text)                      # B: a list? of which kind?
    rows = mantras_listed(kind, text + its Devanagari, scope)  # A: the stored names and IDs
    # C: rows mean the route `list`; nothing from either means the normal path

A missed list goes the normal way and is answered by search. A wrong list cannot happen: a
name that is not in the tables gives no rows.

- **D-58:** a main metre gives its family, one row per stored name, the main metre first. Each
  row is shown by its stored name with its own count. The reply never says a variant is the
  same metre.
- **#265, the lead's answer of 4 Dec:** a deity or a seer comes back the same way when session
  A's reader gives one row per stored form, the form the question named first: the reply says
  how many stored names match the words the question typed, never that they are one deity or
  seer, and shows at most NAME_ROWS_SHOWN of them. A reader that gives one merged row, as
  today's does, is answered as before.
- **D-59:** some Atharvaveda mantras are left out of the deity, seer and metre lists until the
  society answers (session A's reader does that). The reply says so, so it never promises a
  complete list. A list of other Vedas only leaves nothing out and does not say it.
- **4.1:** a Veda named in the question limits the list to that Veda: the count, the mantras
  shown, the reply's text and the references. Its name never reaches the name lookup. A name
  with no mantra in the Veda asked goes the normal way, as a name not in the tables does.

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
from vedic.search.lists import ListKind, ListRequest, without_vedas

FIRST_ROW_SHOWN = 50  # mantras shown for the first (or only) name
OTHER_ROW_SHOWN = 10  # mantras shown for each further name of a metre family
# #265, the lead's answer of 4 Dec: a deity or seer list comes back one row per stored name.
# At most this many rows are shown, the name asked for first; the reply says how many there
# are. A metre family shows every row, as before.
NAME_ROWS_SHOWN = 6
CAPPED_KINDS = frozenset({"deity", "seer"})
LEFT_OUT_KINDS = frozenset({"deity", "seer", "metre"})  # D-59
LEFT_OUT_VEDA = "atharva"  # D-59, D-66: every left-out mantra is of the Atharvaveda

# Until session B's parser knows a meaning question ("what does the word X mean"), such a
# question never goes to the list route (#66). It takes the normal path.
_MEANING = re.compile(
    r"\b(mean|means|meaning|meanings|matlab|arth|artha)\b|अर्थ|मतलब|माने", re.IGNORECASE
)


class StoredRow(Protocol):
    """One row of session A's `mantras_listed`: a stored name and its mantras. A's rows also
    carry `typed`, the words of the question that matched, the same on every row; it is read
    when there, as session D's fake reader has none."""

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
    vedas: tuple[str, ...] = ()  # the Vedas asked for (4.1), in Veda order; () is all four
    # The metre asked for, when its own row has no mantra in the Vedas asked and only variants
    # are left (D-58). None when the first row is the name asked for.
    family_of: str | None = None
    # The words of the question that matched, as session A's reader gives them; "" when not
    # known. A deity's or seer's rows all match them, but not always the first row's name.
    matched: str = ""

    @property
    def name(self) -> str:
        """The name the list is of: the first row's, or the metre asked for."""
        return self.family_of or self.rows[0].name

    @property
    def matched_by(self) -> str:
        """What every row of the list matches, for the reply of several stored names. A seer's
        full names found by their first word all match the words typed, but not the first full
        name (#265: 47 seer lists of the full library, 4 Dec). A metre family is of its main
        metre (D-58)."""
        if self.kind in CAPPED_KINDS and self.matched.strip():
            return self.matched.strip()
        return self.name

    @property
    def may_leave_out(self) -> bool:
        """Whether D-59 and D-66 may leave mantras out of this list."""
        return self.kind in LEFT_OUT_KINDS and (not self.vedas or LEFT_OUT_VEDA in self.vedas)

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


def _typed(row: StoredRow) -> str:
    """The words of the question that matched the row, or "" when the reader gives none."""
    typed = getattr(row, "typed", "")
    return typed if isinstance(typed, str) else ""


def list_finder(parse: ListParser, lookup: RowsLookup) -> ListFinder:
    """Session B's parser and session A's lookup as the understand step's list finder."""

    def find(question: str) -> Listing | None:
        if asks_meaning(question):
            return None
        request = parse(question)
        if request is None:
            return None
        vedas = request.vedas
        found = lookup(request.kind, with_devanagari(without_vedas(question)))
        rows = []
        for row in found:
            wanted = (m for m in row.mantra_ids if not vedas or parse_mantra_id(m)[0] in vedas)
            ids = tuple(sorted(dict.fromkeys(wanted), key=mantra_order))
            if ids:
                rows.append(ListRow(name=row.name, mantra_ids=ids))
        if not rows:
            return None
        asked = found[0].name
        return Listing(
            kind=request.kind,
            rows=tuple(rows),
            vedas=vedas,
            family_of=asked if rows[0].name != asked else None,
            matched=_typed(found[0]),
        )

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


def rows_shown(listing: Listing) -> int:
    """How many of the list's rows are shown: every row, except past NAME_ROWS_SHOWN for a
    deity or a seer (#265)."""
    if listing.kind in CAPPED_KINDS:
        return min(len(listing.rows), NAME_ROWS_SHOWN)
    return len(listing.rows)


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
        for number, row in enumerate(listing.rows[: rows_shown(listing)])
    )
    return ShownList(
        kind=listing.kind,
        total=listing.total,
        rows=rows,
        complete=not listing.may_leave_out,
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
        "all": "They are listed below.",
        "first": "The first {shown} are listed below.",
        "each": "Each name is listed below with its count and its first mantras.",
        "each_first": (
            "The first {shown} names are listed below, each with its count and its first mantras."
        ),
        "left_out": "Some Atharvaveda mantras are not in this list until their source is checked.",
    },
    "hi-Deva": {
        "all": "वे नीचे दिए गए हैं।",
        "first": "पहले {shown} नीचे दिए गए हैं।",
        "each": "हर नाम अपनी संख्या और पहले मन्त्रों के साथ नीचे दिया गया है।",
        "each_first": "पहले {shown} नाम अपनी संख्या और पहले मन्त्रों के साथ नीचे दिए गए हैं।",
        "left_out": "अथर्ववेद के कुछ मन्त्र स्रोत की जाँच होने तक इस सूची में नहीं हैं।",
    },
    "hi-Latn": {
        "all": "Ve neeche diye gaye hain.",
        "first": "Pehle {shown} neeche diye gaye hain.",
        "each": "Har naam apni sankhya aur pehle mantron ke saath neeche diya gaya hai.",
        "each_first": (
            "Pehle {shown} naam apni sankhya aur pehle mantron ke saath neeche diye gaye hain."
        ),
        "left_out": (
            "Atharvaveda ke kuchh mantra srot ki jaanch hone tak is soochi mein nahin hain."
        ),
    },
}

# A list of several stored names: a metre family (D-58), or a deity's or a seer's stored forms
# (#265). (all Vedas, the Vedas named). The words never say that two names are the same metre,
# deity or seer: each row is shown under its own stored name, with its own count.
_FAMILY: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "metre": (
            "The library has {total} mantras under {names} metre names that contain {name}.",
            "The library has {total} mantras of {veda} under {names} metre names that contain "
            "{name}.",
        ),
        "deity": (
            "The library has {total} mantras under {names} stored deity names that match {name}.",
            "The library has {total} mantras of {veda} under {names} stored deity names that "
            "match {name}.",
        ),
        "seer": (
            "The library has {total} mantras under {names} stored seer names that match {name}.",
            "The library has {total} mantras of {veda} under {names} stored seer names that "
            "match {name}.",
        ),
    },
    "hi-Deva": {
        "metre": (
            "पुस्तकालय में {total} मन्त्र छन्द के {names} ऐसे नामों में हैं जिनमें {name} आता है।",
            "पुस्तकालय में {veda} के {total} मन्त्र छन्द के {names} ऐसे नामों में हैं जिनमें {name} आता है।",
        ),
        "deity": (
            "पुस्तकालय में {total} मन्त्र देवता के {names} संगृहीत नामों में हैं जो {name} से मेल खाते हैं।",
            "पुस्तकालय में {veda} के {total} मन्त्र देवता के {names} संगृहीत नामों में हैं जो {name} से मेल खाते हैं।",
        ),
        "seer": (
            "पुस्तकालय में {total} मन्त्र ऋषि के {names} संगृहीत नामों में हैं जो {name} से मेल खाते हैं।",
            "पुस्तकालय में {veda} के {total} मन्त्र ऋषि के {names} संगृहीत नामों में हैं जो {name} से मेल खाते हैं।",
        ),
    },
    "hi-Latn": {
        "metre": (
            "Pustakalaya mein {total} mantra chhand ke {names} aise naamon mein hain "
            "jinmein {name} aata hai.",
            "Pustakalaya mein {veda} ke {total} mantra chhand ke {names} aise naamon mein hain "
            "jinmein {name} aata hai.",
        ),
        "deity": (
            "Pustakalaya mein {total} mantra devata ke {names} sangrihit naamon mein hain "
            "jo {name} se mel khaate hain.",
            "Pustakalaya mein {veda} ke {total} mantra devata ke {names} sangrihit naamon mein "
            "hain jo {name} se mel khaate hain.",
        ),
        "seer": (
            "Pustakalaya mein {total} mantra rishi ke {names} sangrihit naamon mein hain "
            "jo {name} se mel khaate hain.",
            "Pustakalaya mein {veda} ke {total} mantra rishi ke {names} sangrihit naamon mein "
            "hain jo {name} se mel khaate hain.",
        ),
    },
}


# The same, for a list of the Vedas named in the question (4.1). {veda} is their names.
_KINDS_IN_VEDA: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "deity": (
            "The library has {count} mantras of {veda} whose deity is {name}.",
            "The library has one mantra of {veda} whose deity is {name}.",
        ),
        "seer": (
            "The library has {count} mantras of {veda} whose seer is {name}.",
            "The library has one mantra of {veda} whose seer is {name}.",
        ),
        "metre": (
            "The library has {count} mantras of {veda} whose metre is {name}.",
            "The library has one mantra of {veda} whose metre is {name}.",
        ),
        "word": (
            "The word {name} occurs in the pada text of {count} mantras of {veda} in the library.",
            "The word {name} occurs in the pada text of one mantra of {veda} in the library.",
        ),
    },
    "hi-Deva": {
        "deity": (
            "पुस्तकालय में {veda} के {count} मन्त्र हैं जिनके देवता {name} हैं।",
            "पुस्तकालय में {veda} का एक मन्त्र है जिसके देवता {name} हैं।",
        ),
        "seer": (
            "पुस्तकालय में {veda} के {count} मन्त्र हैं जिनके ऋषि {name} हैं।",
            "पुस्तकालय में {veda} का एक मन्त्र है जिसके ऋषि {name} हैं।",
        ),
        "metre": (
            "पुस्तकालय में {veda} के {count} मन्त्र हैं जिनका छन्द {name} है।",
            "पुस्तकालय में {veda} का एक मन्त्र है जिसका छन्द {name} है।",
        ),
        "word": (
            "{name} शब्द पुस्तकालय में {veda} के {count} मन्त्रों के पदपाठ में आता है।",
            "{name} शब्द पुस्तकालय में {veda} के एक मन्त्र के पदपाठ में आता है।",
        ),
    },
    "hi-Latn": {
        "deity": (
            "Pustakalaya mein {veda} ke {count} mantra hain jinke devata {name} hain.",
            "Pustakalaya mein {veda} ka ek mantra hai jiske devata {name} hain.",
        ),
        "seer": (
            "Pustakalaya mein {veda} ke {count} mantra hain jinke rishi {name} hain.",
            "Pustakalaya mein {veda} ka ek mantra hai jiske rishi {name} hain.",
        ),
        "metre": (
            "Pustakalaya mein {veda} ke {count} mantra hain jinka chhand {name} hai.",
            "Pustakalaya mein {veda} ka ek mantra hai jiska chhand {name} hai.",
        ),
        "word": (
            "{name} shabd pustakalaya mein {veda} ke {count} mantron ke padpaath mein aata hai.",
            "{name} shabd pustakalaya mein {veda} ke ek mantra ke padpaath mein aata hai.",
        ),
    },
}
# Each Veda's name in the reply, and the word that joins the last two.
_VEDA_NAME: dict[str, dict[str, str]] = {
    "en": {
        "rig": "the Rigveda",
        "sama": "the Samaveda",
        "yajur": "the Yajurveda",
        "atharva": "the Atharvaveda",
    },
    "hi-Deva": {"rig": "ऋग्वेद", "sama": "सामवेद", "yajur": "यजुर्वेद", "atharva": "अथर्ववेद"},
    "hi-Latn": {
        "rig": "Rigveda",
        "sama": "Samaveda",
        "yajur": "Yajurveda",
        "atharva": "Atharvaveda",
    },
}
_AND = {"en": "and", "hi-Deva": "और", "hi-Latn": "aur"}


def _vedas_text(vedas: Sequence[str], key: str) -> str:
    """One Veda by its name, two joined by "and", more with commas and "and" before the last."""
    names = [_VEDA_NAME[key][veda] for veda in vedas]
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} {_AND[key]} {names[-1]}"


def list_text(listing: Listing, *, language: str, script: str) -> str:
    """The reply above the list, in the user's language, built by code."""
    key = ("hi-Latn" if script == "Latn" else "hi-Deva") if language == "hi" else "en"
    more = _MORE[key]
    veda = _vedas_text(listing.vedas, key) if listing.vedas else ""
    if len(listing.rows) > 1 and listing.kind in _FAMILY[key]:  # D-58, and #265
        family = _FAMILY[key][listing.kind][1 if veda else 0]
        shown = rows_shown(listing)
        parts = [
            family.format(
                total=listing.total, names=len(listing.rows), name=listing.matched_by, veda=veda
            ),
            more["each"] if shown == len(listing.rows) else more["each_first"].format(shown=shown),
        ]
    else:
        count = listing.total
        many, one = (_KINDS_IN_VEDA if veda else _KINDS)[key][listing.kind]
        # The row's own stored name: a metre's variant left alone in a Veda is shown as itself.
        name = listing.rows[0].name
        parts = [(one if count == 1 else many).format(count=count, name=name, veda=veda)]
        parts.append(
            more["all"] if count <= FIRST_ROW_SHOWN else more["first"].format(shown=FIRST_ROW_SHOWN)
        )
    if listing.may_leave_out:
        parts.append(more["left_out"])
    return " ".join(parts)
