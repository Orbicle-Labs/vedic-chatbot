"""#382: a question that quotes one library mantra is never sent to a list or away unsearched.

In D's judged full runs, six regression360 questions put a mantra's words in quotation marks
and asked what they teach. Code took four to the list route: a mantra word near "के" and a
word cue such as "शब्द" or "पद" read as a list. The understand model sent two out of scope.
All six were lost, though session B's exact index finds each one's gold mantra from its quoted
words, and no other mantra.

The guard reads positive evidence from the question itself: a segment in quotation marks, in
Devanagari, whose words are the words of exactly one mantra of the scope (session B's exact or
quote tier). Then:

- the list finder finds no list, so the model routes the question as any other;
- a model route of `out_of_scope` becomes `mantra_quote`, so the exact arm finds the quote.

Quotation marks matter. Without them, "which mantras are in the अनुष्टुप् metre" would count,
since a metre's name and "छन्द" can be a mantra's words too (exact-v0's l0127).

C's line of 5 Dec passed on D's three judged draws (C's log, 5ce60f2), and the guard is on
since D-76: `build_services` wires it. `Services.find_quoted` keeps `no_quotes` as its default
for a `Services` built by hand, such as a test's.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Protocol

from vedic.answer.lists import ListFinder, Listing
from vedic.contracts.models import Route

QuoteFinder = Callable[[str], str | None]  # the question to the one mantra it quotes, or None

# A segment in straight or curly quotation marks, single or double.
_QUOTED = re.compile(r"""'([^']+)'|"([^"]+)"|‘([^’]+)’|“([^”]+)”""")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
MIN_QUOTED_WORDS = 2  # as session B's quote tier asks (`exact.MIN_QUOTE_WORDS`)
QUOTE_TIERS = frozenset({"exact", "quote"})  # the tiers that read the quoted words themselves


class _Match(Protocol):
    @property
    def mantra_id(self) -> str: ...

    @property
    def tier(self) -> str: ...


class TextIndex(Protocol):
    """Session B's `MantraTextIndex`, or a fake of it."""

    def match_text(self, text: str) -> Sequence[_Match]: ...


def no_quotes(question: str) -> str | None:
    """The default: the guard is off, and no question counts as quoting a mantra."""
    return None


def quoted_segments(question: str) -> list[str]:
    """The segments in quotation marks that are Devanagari text of two words or more."""
    segments = (next(g for g in m.groups() if g) for m in _QUOTED.finditer(question))
    return [
        s.strip() for s in segments if _DEVANAGARI.search(s) and len(s.split()) >= MIN_QUOTED_WORDS
    ]


def quote_finder(index: TextIndex) -> QuoteFinder:
    """The guard's finder over a scope's exact index: the one mantra whose words the
    question's quoted segments give, or None when they give none or more than one."""

    def find(question: str) -> str | None:
        found: set[str] = set()
        for segment in quoted_segments(question):
            hits = {m.mantra_id for m in index.match_text(segment) if m.tier in QUOTE_TIERS}
            if len(hits) == 1:
                found |= hits
        return next(iter(found)) if len(found) == 1 else None

    return find


def guarded_lists(find_list: ListFinder, find_quoted: QuoteFinder) -> ListFinder:
    """The list finder, finding no list for a question that quotes one library mantra."""
    if find_quoted is no_quotes:
        return find_list

    def find(question: str) -> Listing | None:
        if find_quoted(question) is not None:
            return None
        return find_list(question)

    return find


def quote_route(route: Route, quoted: str | None) -> Route:
    """The model's route, except that a question quoting a library mantra is not sent away
    unsearched: `out_of_scope` becomes `mantra_quote`."""
    if route is Route.OUT_OF_SCOPE and quoted is not None:
        return Route.MANTRA_QUOTE
    return route
