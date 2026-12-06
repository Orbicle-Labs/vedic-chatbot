"""Lists by code (D-54): notice a question that asks for the mantras of a deity, a seer or a
metre, or for where a word occurs. Agreed with session C on #60.

The split, as session C settled it on #57 and #60:

    request = parse_list_request(text)                 # B: is a list asked, and of which kind
    row = mantras_listed(request.kind, text, scope)    # A: the stored name and the IDs
    # C: a row means the route `list`; None from either means the normal path

`parse_list_request` reads two cues by code:

1. A list cue: "which mantras", "how many mantras", "list of mantras", "mantras of/to/by ...",
   "कौन से मंत्र", "कितने मंत्र", "मंत्रों की सूची", "kaun se mantra", "kitne mantra". For a
   word, "where does the word ... occur" and "शब्द ... कहाँ आता है" are enough: the "where"
   is needed, since "which spellings of the word ... appear" asks about one mantra (#382).
   The quantifier must stand next to the mantra word: at most two words before it, or, for a
   Hindi quantifier, two words after it ("... के मंत्र कौन से हैं"), except "किन" and "किस",
   which stand before their noun. A Veda's name, and an "of the" right before a plural mantra
   word, are not counted ("which Rig Veda mantras", "which of the mantras"). "Of/to/by ..."
   counts only after a plural ("mantras of", "मंत्रों के"). After "what do", "what does" or
   "what did", a mantra word gives no cue: "what do mantras say about ..." asks what they say,
   not for mantras (C on #382). A loose cue, a mantra word and a "what" or
   "all" anywhere, sent 9 of the 360 regression questions, each about one hymn's content, to a
   list (C on #382).
2. A kind cue: deity, devata, god, "addressed to", देवता (deity); seer, rishi, sage, ऋषि
   (seer); metre, chhanda, छन्द (metre); word, shabda, pada, शब्द (word).

With two kinds, the first one named wins. Anything not read for sure gives None, and the
question goes the normal way: a missed list is answered by search, a wrong list never happens.

A Veda named in the question ("in the Rigveda", "सामवेद के", "Rigved ke") limits the list to
that Veda (4.1); two named give both, none named gives all four. The Veda's name is taken out
of the text before a name is looked up, so "the Atharva Veda" never finds a seer "Atharva".

An optional `lookup` (session A's `mantras_listed`, or a fake of it) also checks the name: then
a kind whose name is not in the tables falls to the next kind, and the request carries the name.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from itertools import pairwise
from typing import Literal, Protocol

from vedic.contracts.models import Frozen
from vedic.core.ids import VEDAS
from vedic.db.lib_read import Scope, mantras_listed
from vedic.search.references import Veda, veda_names
from vedic.search.tokens import tokens

ListKind = Literal["deity", "seer", "metre", "word"]

# What stands in for a Veda's name taken out of a question: a comma, so that the words on
# either side are never read as one name of two words.
_VEDA_GAP = " , "
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
# A sentence ends at . ? ! । or ॥ before a space or the end, so "1.2.3" stays whole.
_SENTENCE_END = re.compile(r"[.?!।॥]+(?=\s|$)")
_RIK = "ऋक्"  # the Rigveda, and also the word for a verse
_SHORT_FORM = 3  # the most letters a Latin short form has: AVS


class ListRequest(Frozen):
    kind: ListKind
    typed: str | None = None  # the words that named it, as typed, when a lookup checked it
    name: str | None = None  # the name as stored in session A's tables, when a lookup checked it
    vedas: tuple[Veda, ...] = ()  # the Vedas the question names, in Veda order; () is all four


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
    "sabhi", "sare", "saare", "kin", "kis", "कौन", "कितने", "कितना", "सभी", "सारे", "किन",
    "किस", "सूची",
}  # fmt: skip
# The plural forms, for "mantras of/to/by ...": "the hymn addressed to Agni" names one hymn.
_PLURAL_MANTRA = {
    "mantras", "mantron", "mantro", "richas", "verses", "hymns", "मंत्रों", "मन्त्रों", "ऋचाओं",
    "सूक्तों",
}  # fmt: skip
# Hindi may put its quantifier after the noun ("मंत्र कौन से हैं"); English never does, and an
# English "what" after "hymn" begins the next clause ("in the Indra hymn, what does ...").
# "किन" and "किस" stand before their noun ("किस मंत्र में"). After the mantra word they ask
# about something in one mantra ("इस मंत्र में किन गुणों से ...").
_ENGLISH_QUANTIFIER = {"which", "what", "all", "list", "many", "every"}
_BEFORE_ONLY = {"kin", "kis", "किन", "किस"}
_QUANTIFIER_AFTER = _QUANTIFIER - _ENGLISH_QUANTIFIER - _BEFORE_ONLY
_NEAR = 2  # the most words between a quantifier and its mantra word, the quantifier included
# Not counted right before a plural mantra word: "which of the mantras", "how many of these
# hymns". Only as a pair: "the" alone would let in "what is the mantra ...". Only before a
# plural: "which part of the hymn ..." asks about one hymn (A on #388).
_OF_THE = {("of", "the"), ("of", "these"), ("of", "those")}
# "What do (the) mantras say about ...": "what" is what they say, so the question asks for
# content, not for mantras (C on #382, 7442200000). "Which mantras do ..." still asks for them.
_ASKS_WHAT_THEY_DO = {(wh, aux) for wh in ("what", "which") for aux in ("do", "does", "did")}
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
_WHERE = {"where", "kahan", "kahaan", "kaha", "कहाँ", "कहां"}


def _asks_what_they_do(words: Sequence[str]) -> bool:
    return any(pair in _ASKS_WHAT_THEY_DO for pair in pairwise(words))


def _has_list_cue(words: Sequence[str]) -> bool:
    """`words` are the tokens of one sentence of the question, with the Vedas' names taken
    out, so "which Rig Veda mantras" reads as "which mantras". One sentence at a time, so a
    lead-in ("What did the seer see? Which mantras are his?") does not reach the next."""
    for index, word in enumerate(words):
        if word not in _MANTRA or _asks_what_they_do(words[:index]):
            continue
        of_the = word in _PLURAL_MANTRA and tuple(words[max(index - 2, 0) : index]) in _OF_THE
        start = index - 2 if of_the else index
        before = words[max(start - _NEAR, 0) : start]
        after = words[index + 1 : index + 1 + _NEAR]
        if set(before) & _QUANTIFIER or set(after) & _QUANTIFIER_AFTER:
            return True  # "which mantras", "कौन से मंत्र", "देवता के मंत्र कौन से हैं"
        if word in _PLURAL_MANTRA and after and after[0] in _AFTER_MANTRA:
            return True  # "mantras of Agni", "मंत्रों के", "mantras addressed to ..."
    return False


def _kinds_in_order(words: Sequence[str]) -> list[ListKind]:
    first: dict[ListKind, int] = {}
    for index, word in enumerate(words):
        for kind, cues in _KIND_CUES.items():
            if word in cues and kind not in first:
                first[kind] = index
    return sorted(first, key=lambda kind: first[kind])


def _counts_in_a_list(typed: str) -> bool:
    """Whether a Veda's name, as typed, names the Veda in a list question, where no numbers
    follow it to show that it does. A full name counts in any script and case, and so does a
    Devanagari short form with its sign (ऋ०). A Latin short form counts only in bare capitals:
    RV, SV, YV, AV, AVS, VS. Dotted or small, it may mean something else ("s.v." is "under
    the word"), and ऋक् alone is also the word for a verse."""
    if _DEVANAGARI.search(typed):
        return typed != _RIK
    letters = typed.replace(".", "").replace(" ", "")
    return len(letters) > _SHORT_FORM or (letters.isupper() and "." not in typed)


def _list_vedas(prepared: str) -> list[tuple[Veda, int, int]]:
    """The Vedas named in an NFC question that count for a list, with their spans."""
    return [
        (veda, start, end)
        for veda, start, end in veda_names(prepared)
        if _counts_in_a_list(prepared[start:end])
    ]


def vedas_named(text: str) -> tuple[Veda, ...]:
    """The Vedas a list question names, each once, in Veda order (rig, sama, yajur, atharva)."""
    named = {veda for veda, _, _ in _list_vedas(unicodedata.normalize("NFC", text))}
    return tuple(veda for veda in VEDAS if veda in named)


def without_vedas(text: str) -> str:
    """The question in NFC with each Veda's name that counts for a list taken out, for the
    name lookup. Every other character keeps its place in the text."""
    prepared = unicodedata.normalize("NFC", text)
    parts: list[str] = []
    done = 0
    for _, start, end in _list_vedas(prepared):
        parts += [prepared[done:start], _VEDA_GAP]
        done = end
    return "".join([*parts, prepared[done:]])


def parse_list_request(
    text: str, *, lookup: NameLookup | None = None, scope: Scope = "full"
) -> ListRequest | None:
    """The kind of list the question asks for, or None. With a lookup, the name is checked too.
    The request carries the Vedas the question names."""
    words = tokens(text)
    if set(words) & _MEANING:
        return None  # "What does the word X mean in these mantras?" asks for a meaning
    kinds = _kinds_in_order(words)
    if not kinds:
        return None
    asks_for_word = "word" in kinds and bool(set(words) & _OCCURS) and bool(set(words) & _WHERE)
    sentences = _SENTENCE_END.split(without_vedas(text))
    if not any(_has_list_cue(tokens(part)) for part in sentences) and not asks_for_word:
        return None
    vedas = vedas_named(text)
    if lookup is None:
        return ListRequest(kind=kinds[0], vedas=vedas)
    rest = without_vedas(text)
    for kind in kinds:
        rows = lookup(kind, rest, scope)
        if rows:  # a metre's family gives several rows; the first names the list
            return ListRequest(kind=kind, typed=rows[0].typed, name=rows[0].name, vedas=vedas)
    return None
