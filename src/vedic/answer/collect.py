"""The deep path's collect, choose and read steps (ARCHITECTURE 6.3, D2 to D4, task C3.2).

- **Collect (D2):** session B's normal search runs once for each sub-question of the plan, all
  at the same moment. The mantras tagged with the plan's topics join as one more ranking (B's
  theme retrieval, task B3.1; none until the topic tags exist).
- **Choose (D3):** code ranks the mantras by reciprocal rank fusion over those rankings, with
  k = 60 as in search. A tie goes to the mantra more works agree on, then to the one found
  first. At most `deep.max_mantras`.
- **Read (D4):** the chosen mantras' whole commentaries, mantra by mantra in rank order, each
  record whole and in its order, until `deep.max_read_tokens`. A record that does not fit is
  left out, never cut, and the next ones are still tried.

Tokens are estimated from characters, on the safe side (docs/experiments/token-ratio.md), with
an overhead for each passage as a cited document, so the limit holds for the real call.
"""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from vedic.answer.paths import Library
from vedic.contracts.interfaces import Retriever
from vedic.contracts.models import Candidate, Passage, Understanding
from vedic.core.config import load_config

RRF_K = 60
DEVANAGARI_CHARS_PER_TOKEN = 1.2  # Sanskrit's measured 1.20; Hindi is 1.34
OTHER_CHARS_PER_TOKEN = 2.7  # English measured 2.77
# What a passage costs as a cited document beyond its text: its title and the wrapping of
# each of its sentence blocks. The first live deep call read 274 passages that the text
# estimate put at 60,000 tokens, and the call's input was about 101,000: about 150 each.
DOCUMENT_OVERHEAD_TOKENS = 150

# Topic IDs -> the mantras tagged with them, strongest tag first. Session B's theme retrieval.
TopicMantras = Callable[[Sequence[str]], Sequence[str]]


def no_topic_mantras(topic_ids: Sequence[str]) -> Sequence[str]:
    return ()


class DeepSettings(BaseModel):
    """The `deep` section of session B's config/pipeline.yaml, as far as these steps use it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_mantras: int = 20
    max_read_tokens: int = 60_000
    time_limit_s: float = 40.0  # the gap round runs only while half of it is left

    @classmethod
    def from_pipeline(cls, pipeline: Mapping[str, Any] | None = None) -> DeepSettings:
        config = load_config("pipeline") if pipeline is None else pipeline
        deep = config["deep"]
        settings = cls(
            max_mantras=int(deep["max_mantras"]),
            max_read_tokens=int(deep["max_read_tokens"]),
            time_limit_s=float(deep["time_limit_s"]),
        )
        if min(settings.max_mantras, settings.max_read_tokens, settings.time_limit_s) <= 0:
            raise ValueError("deep.max_mantras, max_read_tokens and time_limit_s must be above 0")
        return settings


def estimate_tokens(text: str) -> int:
    """Tokens of a text, estimated on the safe side from its letters."""
    devanagari = sum(1 for char in text if "ऀ" <= char <= "ॿ")
    other = len(text) - devanagari
    return int(devanagari / DEVANAGARI_CHARS_PER_TOKEN + other / OTHER_CHARS_PER_TOKEN) + 1


class Collected(BaseModel):
    """What search found for the plan: one mantra ranking per sub-question, the tagged
    mantras, and the works that had hits on each mantra."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rankings: tuple[tuple[str, ...], ...]
    tagged: tuple[str, ...] = ()
    works: dict[str, frozenset[str]]
    candidate_ids: tuple[str, ...] = ()  # every passage search found, for the ask log
    arms: dict[str, int] = {}  # search arm -> passages it found, over all the parts


def _ranking(candidates: Sequence[Candidate]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(c.passage.mantra_id for c in candidates))


async def collect(
    sub_questions: Sequence[Understanding],
    topic_ids: Sequence[str],
    retriever: Retriever,
    *,
    topic_mantras: TopicMantras = no_topic_mantras,
) -> Collected:
    """Search each sub-question, all at once, and read the tagged mantras."""
    found = await asyncio.gather(*(retriever.retrieve(sub) for sub in sub_questions))
    works: dict[str, set[str]] = defaultdict(set)
    for candidates in found:
        for candidate in candidates:
            works[candidate.passage.mantra_id].add(candidate.passage.work_id)
    passage_ids = dict.fromkeys(c.passage.passage_id for cs in found for c in cs)
    return Collected(
        rankings=tuple(_ranking(candidates) for candidates in found),
        tagged=tuple(dict.fromkeys(topic_mantras(topic_ids))) if topic_ids else (),
        works={mantra: frozenset(ids) for mantra, ids in works.items()},
        candidate_ids=tuple(passage_ids),
        arms=dict(Counter(arm for cs in found for c in cs for arm in c.arms)),
    )


def choose_mantras(collected: Collected, *, limit: int) -> list[str]:
    """The mantras to read, best first: fused rank, then the number of works that agree, then
    the order found."""
    score: dict[str, float] = defaultdict(float)
    first: dict[str, int] = {}
    for ranking in (*collected.rankings, collected.tagged):
        for rank, mantra in enumerate(ranking, 1):
            score[mantra] += 1.0 / (RRF_K + rank)
            first.setdefault(mantra, len(first))
    ordered = sorted(
        score,
        key=lambda m: (-score[m], -len(collected.works.get(m, frozenset())), first[m]),
    )
    return ordered[:limit]


def read_whole(
    passages: Sequence[Passage], mantra_ids: Sequence[str], *, max_tokens: int
) -> list[Passage]:
    """The chosen mantras' commentaries, whole records only, mantra by mantra in rank order,
    until the token limit. `passages` come in work, record and passage order, as session A's
    `searched_passages_for_mantras` gives them."""
    records: dict[str, dict[str, list[Passage]]] = defaultdict(dict)
    for passage in passages:
        records[passage.mantra_id].setdefault(passage.record_id, []).append(passage)
    read: list[Passage] = []
    room = max_tokens
    for mantra in mantra_ids:
        for record in records.get(mantra, {}).values():
            cost = sum(estimate_tokens(p.text) + DOCUMENT_OVERHEAD_TOKENS for p in record)
            if cost <= room:
                read.extend(record)
                room -= cost
    return read


async def read_chosen(
    library: Library, mantra_ids: Sequence[str], *, max_tokens: int
) -> list[Passage]:
    """Read the chosen mantras from the library, off the event loop."""
    passages = await asyncio.to_thread(library.passages_of, list(mantra_ids))
    return read_whole(passages, mantra_ids, max_tokens=max_tokens)
