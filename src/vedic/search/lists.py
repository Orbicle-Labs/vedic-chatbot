"""Lists by code (D-54): notice a question that asks for the mantras of a deity, a seer or a
metre, or for where a word occurs. Agreed with session C on #60.

The split, as session C settled it on #57 and #60:

    request = parse_list_request(text)                 # B: is a list asked, and of which kind
    row = mantras_listed(request.kind, text, scope)    # A: the stored name and the IDs
    # C: a row means the route `list`; None from either means the normal path

`parse_list_request` reads two cues by code:

1. A list cue: "which mantras", "how many mantras", "list of mantras", "mantras of/to/by ...",
   "कौन से मंत्र", "कितने मंत्र", "मंत्रों की सूची", "kaun se mantra", "kitne mantra". For a
   word, "where does the word ... occur" and "शब्द ... कहाँ आता है" are enough.
2. A kind cue: deity, devata, god, "addressed to", देवता (deity); seer, rishi, sage, ऋषि
   (seer); metre, chhanda, छन्द (metre); word, shabda, pada, शब्द (word).

With two kinds, the first one named wins. Anything not read for sure gives None, and the
question goes the normal way: a missed list is answered by search, a wrong list never happens.

An optional `lookup` (session A's `mantras_listed`, or a fake of it) also checks the name: then
a kind whose name is not in the tables falls to the next kind, and the request carries the name.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol

from vedic.contracts.models import Frozen
from vedic.db.lib_read import Scope, mantras_listed
from vedic.search.tokens import tokens

ListKind = Literal["deity", "seer", "metre", "word"]


class ListRequest(Frozen):
    kind: ListKind
    typed: str | None = None  # the words that named it, as typed, when a lookup checked it
    name: str | None = None  # the name as stored in session A's tables, when a lookup checked it


class FoundName(Protocol):
    """What session A's `mantras_listed` returns (`MantraListRow`)."""

    @property
    def name(self) -> str: ...

    @property
    def typed(self) -> str: ...


class NameLookup(Protocol):
    """Session A's `mantras_listed(kind, text, scope)`, or a fake of it, typed as A types it."""

    def __call__(self, kind: ListKind, text: str, scope: Scope = "full") -> Sequence[FoundName]:
        """The rows of the stored name found in the text; empty when none. A metre gives its
        family, several rows that share `typed` (D-58)."""
        ...


# Session A's function is the lookup C pairs with this one; mypy checks here that it fits.
A_LOOKUP: NameLookup = mantras_listed

_MANTRA = {
    "mantra", "mantras", "mantram", "mantron", "mantro", "richa", "richas", "verse", "verses",
    "hymn", "hymns", "मंत्र", "मन्त्र", "मंत्रों", "मन्त्रों", "ऋचा", "ऋचाओं", "सूक्त", "सूक्तों",
}  # fmt: skip
_QUANTIFIER = {
    "which", "what", "all", "list", "many", "every", "kaun", "kaunse", "kitne", "kitna",
    "sabhi", "sare", "saare", "kin", "कौन", "कितने", "कितना", "सभी", "सारे", "किन", "सूची",
}  # fmt: skip
_AFTER_MANTRA = {
    "of", "to", "by", "for", "about", "whose", "addressed", "in", "with", "ke", "ka", "ki",
    "के", "का", "की",
}  # fmt: skip
_KIND_CUES: dict[ListKind, set[str]] = {
    "deity": {
        "deity", "deities", "devata", "devta", "devatas", "god", "gods", "goddess", "addressed",
        "देवता", "देवताओं", "दैवत",
    },
    "seer": {
        "seer", "seers", "rishi", "rishis", "risi", "ṛṣi", "sage", "sages", "composed",
        "revealed", "ऋषि", "ऋषियों", "द्रष्टा",
    },
    "metre": {
        "metre", "metres", "meter", "meters", "chhanda", "chhand", "chanda", "chhandas",
        "छन्द", "छंद", "छन्दों", "छंदों",
    },
    "word": {"word", "words", "shabda", "shabd", "pada", "padas", "शब्द", "पद"},
}  # fmt: skip
# A question about meaning is not a list, even with "which mantras" in it (A on #64).
_MEANING = {
    "mean", "means", "meaning", "meanings", "explain", "explains", "explanation", "arth",
    "artha", "matlab", "अर्थ", "मतलब", "तात्पर्य", "भावार्थ", "आशय",
}  # fmt: skip
_OCCURS = {
    "occur", "occurs", "occurring", "appear", "appears", "found", "used", "comes", "aata",
    "aate", "milta", "आता", "आते", "आया", "आए", "मिलता", "मिलते", "प्रयोग",
}  # fmt: skip


def _has_list_cue(words: Sequence[str]) -> bool:
    present = set(words)
    if present & _MANTRA and present & _QUANTIFIER:
        return True
    for index, word in enumerate(words[:-1]):
        if word in _MANTRA and words[index + 1] in _AFTER_MANTRA:
            return True  # "mantras of Agni", "मंत्र के", "mantras addressed to ..."
    return False


def _kinds_in_order(words: Sequence[str]) -> list[ListKind]:
    first: dict[ListKind, int] = {}
    for index, word in enumerate(words):
        for kind, cues in _KIND_CUES.items():
            if word in cues and kind not in first:
                first[kind] = index
    return sorted(first, key=lambda kind: first[kind])


def parse_list_request(
    text: str, *, lookup: NameLookup | None = None, scope: Scope = "full"
) -> ListRequest | None:
    """The kind of list the question asks for, or None. With a lookup, the name is checked too."""
    words = tokens(text)
    if set(words) & _MEANING:
        return None  # "What does the word X mean in these mantras?" asks for a meaning
    kinds = _kinds_in_order(words)
    if not kinds:
        return None
    asks_for_word = "word" in kinds and bool(set(words) & _OCCURS)
    if not _has_list_cue(words) and not asks_for_word:
        return None
    if lookup is None:
        return ListRequest(kind=kinds[0])
    for kind in kinds:
        rows = lookup(kind, text, scope)
        if rows:  # a metre's family gives several rows; the first names the list
            return ListRequest(kind=kind, typed=rows[0].typed, name=rows[0].name)
    return None
