"""Theme retrieval (B3.1, ARCHITECTURE 6.3 D2 and D3): from the topics a deep plan picks to the
mantras tagged with them, best first. It is session C's `TopicMantras` hook in the collect step.

The tags come from session A's `vedic.knowledge.for_search.mantras_for_topics`, read over the
card store. A tag says that a mantra's study card names the topic, with:
- the topic's rank in that card, where 1 is the strongest (the card lists at most 5);
- the works whose passages the card's checked points quote.

Tags are search-only text (rule 7): they choose what is read, never what is shown or cited.

The order, over the topics asked:
1. **Tag strength**, summed over the asked topics a mantra is tagged with: 1 for a rank of 1,
   1/2 for a rank of 2, and so on. A mantra that is strong on one topic comes before one that is
   weak on two (1 against 1/5 + 1/5), and one that is strong on two comes first of all.
2. **The number of works that agree**: the distinct works its card quotes, most first.
3. A's order, which ends in Veda and reference order, so the result is the same every time.

The search rank joins in C's choose step, which fuses this list with each sub-question's search
by reciprocal rank (`vedic.answer.collect.choose_mantras`).

The tags are read once, when the service is built, and kept in memory: a question asks a dict.
If they cannot be read, such as for a scope that has no cards yet, the finder has no tags, logs
`theme_tags_unavailable` once, and the deep path runs on search alone, as it did before B3.1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from fractions import Fraction
from typing import Protocol

import structlog

from vedic.knowledge.for_search import mantras_for_topics

log = structlog.get_logger(__name__)


class ThemeTag(Protocol):
    """What theme retrieval reads of one of session A's tags."""

    @property
    def mantra_id(self) -> str: ...
    @property
    def rank(self) -> int: ...
    @property
    def evidence_works(self) -> tuple[str, ...]: ...


# Every topic of the list -> its tags, as session A's `mantras_for_topics` gives them.
TagsByTopic = Mapping[str, Sequence[ThemeTag]]


def rank_mantras(tags: TagsByTopic, topic_ids: Sequence[str]) -> list[str]:
    """The mantras tagged with any of the topics, best first, each once. A topic with no tags,
    or one that is not in the list, adds nothing."""
    strength: dict[str, Fraction] = {}
    works: dict[str, int] = {}
    first: dict[str, int] = {}
    for topic in dict.fromkeys(topic_ids):
        for tag in tags.get(topic, ()):
            mantra = tag.mantra_id
            strength[mantra] = strength.get(mantra, Fraction(0)) + Fraction(1, max(tag.rank, 1))
            works[mantra] = max(works.get(mantra, 0), len(set(tag.evidence_works)))
            first.setdefault(mantra, len(first))
    return sorted(strength, key=lambda m: (-strength[m], -works[m], first[m]))


class TopicFinder:
    """C's `TopicMantras`: topic IDs -> the mantras tagged with them, best first."""

    def __init__(self, tags: TagsByTopic) -> None:
        self._tags = {topic: tuple(found) for topic, found in tags.items()}

    @property
    def topics(self) -> tuple[str, ...]:
        """The topics of the list it read, tagged or not: none when no tags could be read."""
        return tuple(self._tags)

    @property
    def tagged(self) -> int:
        """How many mantras carry at least one tag: 0 when no tags could be read."""
        return len({tag.mantra_id for found in self._tags.values() for tag in found})

    def __call__(self, topic_ids: Sequence[str]) -> list[str]:
        return rank_mantras(self._tags, topic_ids)


def every_tag(scope: str) -> TagsByTopic:
    """Every topic's tags in the scope, on session A's current topic list: one read of the card
    store and one query for the evidence passages' works."""
    return mantras_for_topics(None, scope)


def topic_finder(scope: str, *, read_tags: Callable[[str], TagsByTopic] = every_tag) -> TopicFinder:
    """Read every tag of the scope once. Blocking: the service calls it in a thread while it is
    built, as it does `exact_index`. A store or topic list that is missing or cannot be opened
    gives a finder with no tags; one that is there but broken still fails, so the build shows
    it. The topic list is A's default (`v1-draft` today, `v1` after #109), so it moves with the
    cards and B needs no change."""
    try:
        tags = read_tags(scope)
    except OSError as error:
        log.warning("theme_tags_unavailable", scope=scope, error=type(error).__name__)
        return TopicFinder({})
    return TopicFinder(tags)
