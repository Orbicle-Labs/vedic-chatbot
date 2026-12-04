"""The special paths (ARCHITECTURE 6.1, task C2.5): a named mantra, compare, coverage and
word meaning.

- Reference and compare: the passages come from the named mantras' own commentaries, not
  from search. The selector still picks the ones that answer, and the writer writes as usual.
- Coverage: which works comment on a mantra. Code answers from the library, with no model.
- Word meaning: search runs as on the normal path, and the passages that hold a meaning of
  the asked word in session A's dictionary go first in the pool (`with_word_meanings`).

The library is read through `Library`, the dictionary through `Dictionary`. Mantra quote
takes the normal path: the search's exact arm already reads a quoted mantra.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal, Protocol, get_args

from vedic.answer.references import WorkNames, mantra_label
from vedic.contracts.models import Candidate, Passage, Route
from vedic.core.text import search_key
from vedic.knowledge.dictionary import entry_key

# Routes that read the named mantras' commentaries instead of searching.
FROM_NAMED_MANTRAS = frozenset({Route.REFERENCE, Route.COMPARE})
MAX_MANTRAS = 3  # a list or a hymn can name many: the first ones are read
MAX_PASSAGES = 80  # the same pool size as search (ARCHITECTURE 6.2)
# The dictionary's share of a word-meaning pool: the dictionary arm's k in
# config/pipeline.yaml.
MAX_WORD_PASSAGES = 20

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


class Dictionary(Protocol):
    """Session A's word-meaning dictionary, `kb.word_meanings` (#342). `passages_for_word`
    gives the searched passages that hold an entry for the key on the given mantras, in the
    order of the mantras, then record and passage order, each once."""

    def passages_for_word(self, key: str, mantra_ids: Sequence[str]) -> list[Passage]: ...


def with_word_meanings(
    dictionary: Dictionary,
    word: str,
    named: Sequence[str],
    candidates: Sequence[Candidate],
) -> list[Candidate]:
    """C2.5 (C's log, 4 Dec): search's pool with the passages that hold a meaning of `word`
    first, marked with the arm `dictionary`. The mantras looked up are the ones the question
    names, or else the pool's own, in pool order: a word asked with no mantra has entries on
    many mantras, so search picks the mantras and the dictionary picks the passage within
    them. A passage search found too keeps its arms. The pool keeps its size, and the
    dictionary brings at most MAX_WORD_PASSAGES. Nothing found leaves the pool as it was.

    The meaning is never shown from the dictionary: the writer quotes the passage as stored,
    and the read step brings the rest of its record."""
    # The dictionary's own key (#342): accents, avagraha and joiners dropped, a colon read as
    # the visarga, as A made the stored keys.
    key = search_key(entry_key(word))
    mantras = list(dict.fromkeys(named or [c.passage.mantra_id for c in candidates]))
    if not key or not mantras:
        return list(candidates)
    found = {p.passage_id: p for p in dictionary.passages_for_word(key, mantras)}
    if not found:
        return list(candidates)
    by_id = {c.passage.passage_id: c for c in candidates}
    first = [
        by_id[pid].model_copy(update={"arms": [*by_id[pid].arms, "dictionary"]})
        if pid in by_id
        else Candidate(passage=passage, fused_score=1.0, arms=["dictionary"])
        for pid, passage in list(found.items())[:MAX_WORD_PASSAGES]
    ]
    moved = {c.passage.passage_id for c in first}
    rest = [c for c in candidates if c.passage.passage_id not in moved]
    return [*first, *rest][: max(MAX_PASSAGES, len(candidates))]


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
