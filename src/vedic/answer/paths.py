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
from typing import Literal, Protocol, get_args

from vedic.answer.references import WorkNames, mantra_label
from vedic.contracts.models import Candidate, Passage, Route

# Routes that read the named mantras' commentaries instead of searching.
FROM_NAMED_MANTRAS = frozenset({Route.REFERENCE, Route.COMPARE})
MAX_MANTRAS = 3  # a list or a hymn can name many: the first ones are read
MAX_PASSAGES = 80  # the same pool size as search (ARCHITECTURE 6.2)

# How the pool's passages are chosen when the named mantras have more than MAX_PASSAGES (4.3):
# - storage: the first ones in the library's order (work, record, passage), as before 4.3. A
#   work late in that order can be left out whole, a named commentator too.
# - balanced: an explicitly named commentator's passages first, then every (mantra, work) in
#   turn, a passage at a time, each from the start of its commentary. The pool keeps the
#   library's order.
# Today's stays the default: the lead changes it, on a measured run (4.3).
NamedAllocation = Literal["storage", "balanced"]
NAMED_ALLOCATION: NamedAllocation = "storage"


class Library(Protocol):
    """What the special paths read from the library."""

    def passages_of(self, mantra_ids: Sequence[str]) -> list[Passage]: ...

    def works_of(self, mantra_id: str) -> list[WorkNames]: ...


def named_pool(
    library: Library,
    mantra_ids: Sequence[str],
    *,
    allocation: NamedAllocation = NAMED_ALLOCATION,
    work_ids: Sequence[str] = (),
) -> list[Candidate]:
    """The commentaries of the named mantras, as a pool for the selector, in the library's
    order, up to the pool size, chosen by `allocation`. `work_ids` are the commentators the
    question names; only the balanced allocation reads them."""
    if allocation not in get_args(NamedAllocation):
        raise ValueError(
            f"allocation must be one of {get_args(NamedAllocation)}, not {allocation!r}"
        )
    passages = library.passages_of(list(dict.fromkeys(mantra_ids))[:MAX_MANTRAS])
    if allocation == "storage":
        chosen = passages[:MAX_PASSAGES]
    else:
        chosen = balanced(passages, work_ids, MAX_PASSAGES)
    return [
        Candidate(passage=passage, fused_score=1.0, arms=["named"], reason="same_mantra")
        for passage in chosen
    ]


def balanced(passages: Sequence[Passage], work_ids: Sequence[str], limit: int) -> list[Passage]:
    """At most `limit` passages: the named commentators' first, then every other (mantra,
    work), each group in turn, a passage at a time from the start of its commentary. Within
    each tier the groups take their turns in the library's order. The passages come back in
    the library's order."""
    groups: dict[tuple[str, str], list[Passage]] = {}
    for passage in passages:
        groups.setdefault((passage.mantra_id, passage.work_id), []).append(passage)
    named = set(work_ids)
    tiers = (
        [group for group in groups.values() if group[0].work_id in named],
        [group for group in groups.values() if group[0].work_id not in named],
    )
    chosen: set[str] = set()
    for tier in tiers:
        depth = 0
        while len(chosen) < limit and any(depth < len(group) for group in tier):
            for group in tier:
                if depth < len(group) and len(chosen) < limit:
                    chosen.add(group[depth].passage_id)
            depth += 1
    return [passage for passage in passages if passage.passage_id in chosen]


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
