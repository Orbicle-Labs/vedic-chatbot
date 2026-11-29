"""Exact resolvers: what code can settle before any model is asked.

In order:

1. Mantra references ("RV 1.1.1", "ऋग्वेद १.१.१"): the question is about named mantras.
2. Pasted mantra text: a long run of Devanagari that closely matches one mantra's text.
3. List questions: "mantras of deity X", "mantras whose seer is Y", "mantras with the word Z".
   These are answered from the tables, with no model.

Anything else goes to the plan step.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

from vedic.core.text import strip_accents, words
from vedic.core.translit import name_key
from vedic.search.indexes import Indexes, NameEntry

from .refs import find_references

ResolutionKind = Literal["mantras", "ambiguous", "missing", "list", "none"]

MAX_NAMED_MANTRAS = 4
PASTED_MIN_CHARS = 18
PASTED_MIN_SCORE = 86.0
PASTED_MARGIN = 4.0

_KIND_CUES: dict[str, tuple[str, ...]] = {
    "devata": ("devata", "devta", "deity", "deities", "god", "देवता", "देव"),
    "rishi": ("rishi", "rishis", "rshi", "seer", "seers", "sage", "ऋषि", "ऋषियों"),
    "chhanda": ("chhanda", "chhand", "chanda", "chhandas", "metre", "meter", "छन्द", "छंद"),
    "word": ("word", "words", "shabd", "shabda", "pada", "शब्द", "पद"),
}
_LIST_CUES = (
    "list", "which mantras", "what mantras", "all mantras", "all the mantras", "mantras of",
    "mantras to", "mantras with", "mantras by", "mantras whose", "mantras where", "how many",
    "kaun se", "kon se", "kaunse", "konse", "kitne", "sabhi mantra", "saare mantra",
    "कौन से", "कौनसे", "किन मन्त्रों", "किन मंत्रों", "किन-किन", "सूची", "सभी मन्त्र",
    "सभी मंत्र", "सारे मन्त्र", "कितने",
)  # fmt: skip
_DEVANAGARI_RUN = re.compile(r"[ऀ-ॿ᳐-᳿꣠-ꣿ]+(?:[\s।॥]+[ऀ-ॿ᳐-᳿꣠-ꣿ]+)*")


@dataclass(frozen=True, slots=True)
class Resolution:
    kind: ResolutionKind
    mantra_ids: tuple[str, ...] = ()
    list_kind: str | None = None  # devata, rishi, chhanda or word
    list_label: str | None = None  # the name or word as stored
    detail: str | None = None  # what matched, for the log

    @property
    def settled(self) -> bool:
        return self.kind != "none"


NONE = Resolution("none")


def resolve(question: str, indexes: Indexes) -> Resolution:
    text = unicodedata.normalize("NFC", question)
    for resolver in (_by_reference, _by_pasted_text, _by_list):
        found = resolver(text, indexes)
        if found.settled:
            return found
    return NONE


def _by_reference(text: str, indexes: Indexes) -> Resolution:
    matches = find_references(text, indexes.has_mantra)
    if not matches:
        return NONE
    ambiguous = [m for m in matches if len(m.mantra_ids) > 1]
    if ambiguous:
        return Resolution("ambiguous", ambiguous[0].mantra_ids, detail=ambiguous[0].text)
    resolved = [m.mantra_ids[0] for m in matches if m.resolved]
    if resolved:
        unique = tuple(dict.fromkeys(resolved))[:MAX_NAMED_MANTRAS]
        return Resolution("mantras", unique, detail=", ".join(m.text for m in matches))
    return Resolution("missing", detail=matches[0].text)


def _by_pasted_text(text: str, indexes: Indexes) -> Resolution:
    """Each long Devanagari run of the question (at most three) against the mantra texts."""
    runs = [
        run
        for run in sorted(_DEVANAGARI_RUN.findall(text), key=len, reverse=True)[:3]
        if len(run) >= PASTED_MIN_CHARS and len(words(run)) >= 3
    ]
    best_by_mantra: dict[str, float] = {}
    for run in runs:
        pasted = strip_accents(run)
        for hit in indexes.mantra_text.search(pasted, 20):
            info = indexes.mantras.get(hit.item_id)
            if info is None:
                continue
            score = max(
                fuzz.partial_ratio(pasted, strip_accents(info.text)),
                fuzz.partial_ratio(pasted, strip_accents(info.pada)) if info.pada else 0.0,
            )
            best_by_mantra[hit.item_id] = max(score, best_by_mantra.get(hit.item_id, 0.0))
    scored = sorted(
        ((score, mantra) for mantra, score in best_by_mantra.items()),
        key=lambda pair: (-pair[0], pair[1]),
    )
    if not scored or scored[0][0] < PASTED_MIN_SCORE:
        return NONE
    best_score, best = scored[0]
    same_text = indexes.mantras[best].text
    rivals = [
        mantra
        for score, mantra in scored[1:]
        if best_score - score < PASTED_MARGIN and indexes.mantras[mantra].text != same_text
    ]
    if rivals:
        return Resolution("ambiguous", (best, *rivals[:3]), detail="pasted text")
    return Resolution("mantras", (best,), detail=f"pasted text ({best_score:.0f})")


def _by_list(text: str, indexes: Indexes) -> Resolution:
    lowered = text.casefold()
    if not any(cue in lowered for cue in _LIST_CUES):
        return NONE
    tokens = re.findall(r"[\wऀ-ॿ]+", text)
    for kind, cues in _KIND_CUES.items():
        if not any(re.search(rf"(?<!\w){re.escape(cue)}(?!\w)", lowered) for cue in cues):
            continue
        if kind == "word":
            for token in tokens:
                key = strip_accents(token)
                if key in indexes.words:
                    return Resolution(
                        "list", tuple(indexes.words[key]), "word", key, detail=f"word {key}"
                    )
            continue
        entry = _find_name(kind, tokens, indexes.names, cues)
        if entry is not None:
            return Resolution(
                "list", entry.mantra_ids, kind, entry.name, detail=f"{kind} {entry.name}"
            )
    return NONE


def _find_name(
    kind: str, tokens: Sequence[str], names: Sequence[NameEntry], cues: Sequence[str]
) -> NameEntry | None:
    """The name of this kind that the question mentions, preferring longer names."""
    by_key = {entry.key: entry for entry in names if entry.kind == kind}
    cue_keys = {name_key(cue) for cue in cues}
    candidates = [
        " ".join(tokens[i : i + n]) for n in (3, 2, 1) for i in range(len(tokens) - n + 1)
    ]
    for candidate in candidates:
        key = name_key(candidate)
        if key and key not in cue_keys and key in by_key:
            return by_key[key]
    return None
