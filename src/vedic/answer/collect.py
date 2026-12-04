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
- **Bounded reading (6.3), behind `DeepSettings.reading`:** `rank`, the default, is the reading
  above. `bounded` shares the same limit across the plan's parts, an equal share each, and
  within a part across every mantra's works, a whole record of each in turn, so one part or
  one work cannot take it all. What a part leaves unused goes to the others. The passages come
  out in the same order as `rank` reads them. Changing the default is the lead's, on a paired
  run.

Tokens are estimated from characters, on the safe side (docs/experiments/token-ratio.md), with
an overhead for each passage as a cited document, so the limit holds for the real call.
"""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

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
# 6.3: rank, today's reading and the default; bounded, shared across parts and works.
DeepReading = Literal["rank", "bounded"]
# M2 (the lead's answer of 3 Dec): whole, today's, shows the deep answer after the check of
# every part; by_part checks each part as the writer leaves it and shows it at once, in order.
DeepShow = Literal["whole", "by_part"]


def no_topic_mantras(topic_ids: Sequence[str]) -> Sequence[str]:
    return ()


class DeepSettings(BaseModel):
    """The `deep` section of session B's config/pipeline.yaml, as far as these steps use it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_mantras: int = 20
    max_read_tokens: int = 60_000
    time_limit_s: float = 40.0  # the gap round runs only while half of it is left
    # 6.3: how the chosen mantras are read. Not in config/pipeline.yaml: a measured run sets it,
    # and the default changes only on the lead's word.
    reading: DeepReading = "rank"
    # M2: how the answer is shown. Not in config/pipeline.yaml. `whole` stays the default until
    # a paired run of the theme questions has measured `by_part`'s time and cost; the lead has
    # already said yes to showing deep answers part by part.
    show: DeepShow = "whole"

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


@dataclass(frozen=True, eq=False)  # one object per record, so it is kept by identity
class _Record:
    mantra_id: str
    work_id: str
    record_id: str
    passages: tuple[Passage, ...]
    cost: int


def _records(passages: Sequence[Passage]) -> dict[str, list[_Record]]:
    """Each mantra's records, whole, in the library's order, with their token cost."""
    grouped: dict[str, dict[str, list[Passage]]] = defaultdict(dict)
    for passage in passages:
        grouped[passage.mantra_id].setdefault(passage.record_id, []).append(passage)
    return {
        mantra: [
            _Record(
                mantra_id=mantra,
                work_id=record[0].work_id,
                record_id=record_id,
                passages=tuple(record),
                cost=sum(estimate_tokens(p.text) + DOCUMENT_OVERHEAD_TOKENS for p in record),
            )
            for record_id, record in records.items()
        ]
        for mantra, records in grouped.items()
    }


def _part_of(mantra_ids: Sequence[str], parts: Sequence[Sequence[str]]) -> dict[str, int]:
    """Each chosen mantra's part: the one where it ranks best, the earlier part on a tie. A
    mantra in no part (a tagged one) belongs to one more part after them."""
    found: dict[str, int] = {}
    for mantra in mantra_ids:
        ranks = [
            (part.index(mantra), number) for number, part in enumerate(parts) if mantra in part
        ]
        found[mantra] = min(ranks)[1] if ranks else len(parts)
    return found


def _groups(records: Sequence[_Record], mantra_ids: Sequence[str]) -> list[list[_Record]]:
    """The records by (mantra, work), each group in the library's order. The groups take turns
    in the order of the work's place on its mantra, then the mantra's rank, so the first work
    of every mantra comes before the second work of any."""
    grouped: dict[tuple[str, str], list[_Record]] = {}
    place: dict[tuple[str, str], int] = {}
    for record in records:
        key = (record.mantra_id, record.work_id)
        place.setdefault(key, sum(1 for m, _ in place if m == record.mantra_id))
        grouped.setdefault(key, []).append(record)
    return [
        grouped[key] for key in sorted(grouped, key=lambda k: (place[k], mantra_ids.index(k[0])))
    ]


@dataclass
class _Shares:
    """The records taken, and the tokens each work and each mantra has had so far."""

    taken: set[_Record]
    by_work: Counter[str]
    by_mantra: Counter[str]


def _in_turn(groups: Sequence[Sequence[_Record]], budget: int, shares: _Shares) -> int:
    """Whole records while they fit `budget`, each group giving its records in its order. The
    turn goes to the work that has had the fewest tokens so far, then the mantra, then the
    groups' order, so no commentator fills the limit on every mantra. A record that does not
    fit is left out, and the next ones are still tried. Returns the tokens taken."""
    spent = 0
    heads = [0] * len(groups)
    while True:
        waiting = [i for i, group in enumerate(groups) if heads[i] < len(group)]
        if not waiting:
            return spent
        turn = min(
            waiting,
            key=lambda i: (
                shares.by_work[groups[i][heads[i]].work_id],
                shares.by_mantra[groups[i][heads[i]].mantra_id],
                i,
            ),
        )
        record = groups[turn][heads[turn]]
        heads[turn] += 1
        if record not in shares.taken and spent + record.cost <= budget:
            shares.taken.add(record)
            shares.by_work[record.work_id] += record.cost
            shares.by_mantra[record.mantra_id] += record.cost
            spent += record.cost


def read_bounded(
    passages: Sequence[Passage],
    mantra_ids: Sequence[str],
    *,
    max_tokens: int,
    parts: Sequence[Sequence[str]] = (),
) -> list[Passage]:
    """6.3: the chosen mantras' commentaries, whole records only, within the token limit, the
    limit shared equally across the parts (the plan's rankings; none: one part) and within a
    part across every mantra's works in turn. What a part leaves unused is then shared by all.
    The passages come in `read_whole`'s order: mantra by mantra in rank order, each in the
    library's order."""
    records = _records(passages)
    chosen = [m for m in dict.fromkeys(mantra_ids) if m in records]
    part_of = _part_of(chosen, parts)
    by_part: dict[int, list[_Record]] = defaultdict(list)
    for mantra in chosen:
        by_part[part_of[mantra]].extend(records[mantra])
    shares = _Shares(taken=set(), by_work=Counter(), by_mantra=Counter())
    if by_part:
        share = max_tokens // len(by_part)
        spent = sum(
            _in_turn(_groups(by_part[part], chosen), share, shares) for part in sorted(by_part)
        )
        everything = [record for part in sorted(by_part) for record in by_part[part]]
        _in_turn(_groups(everything, chosen), max_tokens - spent, shares)
    taken = shares.taken
    return [p for mantra in chosen for r in records[mantra] if r in taken for p in r.passages]


async def read_chosen(
    library: Library,
    mantra_ids: Sequence[str],
    *,
    max_tokens: int,
    reading: DeepReading = "rank",
    parts: Sequence[Sequence[str]] = (),
) -> list[Passage]:
    """Read the chosen mantras from the library, off the event loop: today's reading, or the
    bounded one (6.3) with the plan's rankings as `parts`."""
    passages = await asyncio.to_thread(library.passages_of, list(mantra_ids))
    if reading == "bounded":
        return read_bounded(passages, mantra_ids, max_tokens=max_tokens, parts=parts)
    return read_whole(passages, mantra_ids, max_tokens=max_tokens)
