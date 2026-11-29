"""The special paths (ARCHITECTURE 6.1, task C2.5): a named mantra, compare and coverage.

- Reference and compare: the passages come from the named mantras' own commentaries, not
  from search. The selector still picks the ones that answer, and the writer writes as usual.
- Coverage: which works comment on a mantra. Code answers from the library, with no model.

The library is read through `Library`. Session A's read functions plug in when they land
(#30). Word meaning and mantra quote take the normal path until the dictionary exists: the
search's exact arm already reads a quoted mantra.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from vedic.answer.references import WorkNames, mantra_label
from vedic.contracts.models import Candidate, Passage, Route

# Routes that read the named mantras' commentaries instead of searching.
FROM_NAMED_MANTRAS = frozenset({Route.REFERENCE, Route.COMPARE})
MAX_MANTRAS = 3  # a list or a hymn can name many: the first ones are read
MAX_PASSAGES = 80  # the same pool size as search (ARCHITECTURE 6.2)


class Library(Protocol):
    """What the special paths read from the library."""

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]: ...

    def works_of(self, mantra_id: str) -> list[WorkNames]: ...


def named_pool(library: Library, mantra_ids: Sequence[str]) -> list[Candidate]:
    """The commentaries of the named mantras, as a pool for the selector, in the library's
    order, up to the pool size."""
    passages = library.passages_of(list(dict.fromkeys(mantra_ids))[:MAX_MANTRAS])[:MAX_PASSAGES]
    return [
        Candidate(passage=passage, fused_score=1.0, arms=["named"], reason="same_mantra")
        for passage in passages
    ]


_COVERAGE: Mapping[str, tuple[str, str]] = {
    # language -> (works found, none found). {mantra} and {works} are filled by code.
    "en": (
        "These works in the library comment on {mantra}: {works}.",
        "No work in the library comments on {mantra}.",
    ),
    "hi-Deva": (
        "पुस्तकालय में इन ग्रन्थों में {mantra} पर टीका है: {works}।",
        "पुस्तकालय के किसी ग्रन्थ में {mantra} पर टीका नहीं है।",
    ),
    "hi-Latn": (
        "Pustakalaya mein in granthon mein {mantra} par tika hai: {works}.",
        "Pustakalaya ke kisi granth mein {mantra} par tika nahin hai.",
    ),
}


def coverage_text(library: Library, mantra_id: str, *, language: str, script: str) -> str:
    """Which works comment on the mantra, built by code from the library."""
    key = ("hi-Latn" if script == "Latn" else "hi-Deva") if language == "hi" else "en"
    found, none = _COVERAGE[key]
    mantra = mantra_label(mantra_id, script)
    works = library.works_of(mantra_id)
    if not works:
        return none.format(mantra=mantra)
    names = "; ".join(f"{w.title}, {w.author}" if w.author else w.title for w in works)
    return found.format(mantra=mantra, works=names)
