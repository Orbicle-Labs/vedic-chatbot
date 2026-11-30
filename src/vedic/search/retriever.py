"""The retriever: arms in parallel on every question form, fusion at mantra level, then the pool.

ARCHITECTURE 7.3 and 7.4. The steps:

1. Every enabled arm of config/pipeline.yaml searches every question form at the same moment.
   An arm that fails is logged and left out; the others still count.
2. `fuse_mantras` ranks the mantras: per arm the best rank of any hit on a mantra, summed as
   weight / (k + rank). The top mantras go forward (12).
3. The pool, up to 80 passages, in the order of ARCHITECTURE 7.4:
   1. the passages hit directly, mantra by mantra in fused order, best rank first;
   2. with `pool.add_twins`: each hit passage's twin, the same author's Sanskrit or Hindi work
      on the same mantra (B2.3);
   3. the other commentaries of the same mantras, the user's language first, taken one mantra
      at a time in turn, so the first mantra cannot fill the pool alone;
   4. with `pool.add_group_mantras`: the commentaries of each top mantra's same-text mantras in
      another Veda, the same way, with the fused score of the mantra that brought them in.
      Their reason is `same_mantra`, for the text is the same (B2.3).
   E4 kept the twins (on in config/pipeline.yaml) and found no effect for the same-text step,
   which stays off: the pool is full before it.

Passages come from a `PassageStore`, which reads session A's tables.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import structlog

from vedic.contracts.interfaces import SearchArm
from vedic.contracts.models import Candidate, Hit, Passage, Understanding
from vedic.core.config import load_config
from vedic.search.fusion import RRF_K, MantraScore, fuse_mantras

log = structlog.get_logger("vedic.search")


class PassageStore(Protocol):
    """Read-only access to the searched passages (session A's `lib.passages`)."""

    async def passages(self, passage_ids: Sequence[str]) -> dict[str, Passage]: ...

    async def passages_of_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[Passage]]:
        """The searched passages of each mantra, in work and record order."""
        ...

    async def twins(self, passage_ids: Sequence[str]) -> dict[str, list[Passage]]:
        """For each passage, the searched passages of its twin work on the same mantra."""
        ...

    async def same_text_mantras(self, mantra_ids: Sequence[str]) -> dict[str, list[str]]:
        """For each mantra, the other mantras with the same text, in any Veda."""
        ...


@dataclass(frozen=True)
class RetrieverSettings:
    weights: dict[str, float]  # enabled arms only
    k: dict[str, int]
    rrf_k: int = RRF_K
    top_mantras: int = 12
    max_passages: int = 80
    add_twins: bool = False
    add_group_mantras: bool = False
    twins_per_hit: int | None = None  # at most this many twin passages per hit passage
    max_twins: int | None = None  # at most this many twin passages in the pool

    @classmethod
    def from_pipeline(cls, pipeline: Mapping[str, Any] | None = None) -> RetrieverSettings:
        config = dict(pipeline) if pipeline is not None else load_config("pipeline")
        arms = {name: spec for name, spec in config["arms"].items() if spec.get("enabled")}
        pool = config["pool"]
        return cls(
            weights={name: float(spec["weight"]) for name, spec in arms.items()},
            k={name: int(spec["k"]) for name, spec in arms.items()},
            rrf_k=int(config["fusion"]["k"]),
            top_mantras=int(config["fusion"]["top_mantras"]),
            max_passages=int(pool["max_passages"]),
            add_twins=bool(pool.get("add_twins", False)),
            add_group_mantras=bool(pool.get("add_group_mantras", False)),
            twins_per_hit=_optional_int(pool.get("twins_per_hit")),
            max_twins=_optional_int(pool.get("max_twins")),
        )


Reason = Literal["hit", "twin", "same_mantra", "topic"]


@dataclass
class _PoolEntry:
    passage: Passage
    reason: Reason
    arms: set[str] = field(default_factory=set)
    score: float = 0.0  # the fused score of the mantra that brought the passage in


class PipelineRetriever:
    """The `Retriever` contract over any set of arms."""

    def __init__(
        self, arms: Sequence[SearchArm], store: PassageStore, settings: RetrieverSettings
    ) -> None:
        self._wired = list(arms)  # every arm given, so a copy can enable one that is off here
        self._arms = [arm for arm in arms if arm.name in settings.weights]
        self._store = store
        self._settings = settings

    @property
    def settings(self) -> RetrieverSettings:
        return self._settings

    def with_settings(self, settings: RetrieverSettings) -> PipelineRetriever:
        """A copy over the same arms and store with other settings, for a measured run such
        as a smaller pool (#102) or the pool switches (E4). This retriever is unchanged."""
        return PipelineRetriever(self._wired, self._store, settings)

    async def retrieve(self, understanding: Understanding) -> list[Candidate]:
        hits = await self._search(understanding)
        mantras = fuse_mantras(
            hits,
            self._settings.weights,
            k=self._settings.rrf_k,
            top=self._settings.top_mantras,
        )
        return await self._pool(mantras, hits, understanding.user_language)

    async def _search(self, understanding: Understanding) -> list[Hit]:
        results = await asyncio.gather(
            *(arm.search(understanding, self._settings.k[arm.name]) for arm in self._arms),
            return_exceptions=True,
        )
        hits: list[Hit] = []
        for arm, result in zip(self._arms, results, strict=True):
            if isinstance(result, BaseException):
                log.warning("arm_failed", arm=arm.name, error=type(result).__name__)
                continue
            hits.extend(result)
        return hits

    async def _pool(
        self, mantras: Sequence[MantraScore], hits: Sequence[Hit], user_language: str
    ) -> list[Candidate]:
        limit = self._settings.max_passages
        score = {m.mantra_id: m.score for m in mantras}
        mantra_arms = {m.mantra_id: set(m.best_ranks) for m in mantras}
        pool: dict[str, _PoolEntry] = {}

        # 1. Passages hit directly, mantra by mantra, best rank first.
        best: dict[str, tuple[int, str, str]] = {}
        arms_of: dict[str, set[str]] = {}
        for hit in hits:
            if hit.passage_id is None or hit.mantra_id not in score:
                continue
            arms_of.setdefault(hit.passage_id, set()).add(hit.arm)
            current = best.get(hit.passage_id)
            candidate = (hit.rank, hit.passage_id, hit.mantra_id)
            if current is None or candidate < current:
                best[hit.passage_id] = candidate
        order = {m.mantra_id: index for index, m in enumerate(mantras)}
        hit_ids = sorted(best, key=lambda pid: (order[best[pid][2]], best[pid][0], pid))[:limit]
        found = await self._store.passages(hit_ids)
        for passage_id in hit_ids:
            if passage_id in found:
                passage = found[passage_id]
                pool[passage_id] = _PoolEntry(
                    passage, "hit", arms_of[passage_id], score[passage.mantra_id]
                )

        # 2. The twin work's passage on the same mantra, for each hit passage in pool order.
        if self._settings.add_twins and pool and len(pool) < limit:
            twins = await self._store.twins(list(pool))
            per_hit, most = self._settings.twins_per_hit, self._settings.max_twins
            added = 0
            for passage_id in list(pool):
                if len(pool) >= limit or (most is not None and added >= most):
                    break  # a limit reached ends the twin step for every later hit too
                taken = 0
                for twin in twins.get(passage_id, []):
                    if len(pool) >= limit or (most is not None and added >= most):
                        break
                    if per_hit is not None and taken >= per_hit:
                        break
                    if twin.passage_id not in pool:
                        entry = pool[passage_id]
                        pool[twin.passage_id] = _PoolEntry(
                            twin, "twin", set(entry.arms), entry.score
                        )
                        added += 1
                        taken += 1

        # 3. Other commentaries of the same mantras, one mantra at a time in turn.
        if len(pool) < limit:
            top = [m.mantra_id for m in mantras]
            by_mantra = await self._store.passages_of_mantras(top)
            sources = [(m, by_mantra.get(m, [])) for m in top]
            _take_in_turn(pool, limit, sources, user_language, score, mantra_arms)

        # 4. Commentaries of the same-text mantras in another Veda, the same way.
        if self._settings.add_group_mantras and len(pool) < limit:
            top = [m.mantra_id for m in mantras]
            groups = await self._store.same_text_mantras(top)
            seen = set(top)
            others: list[tuple[str, str]] = []  # (the other mantra, the top mantra it is for)
            for mantra_id in top:
                for other in groups.get(mantra_id, []):
                    if other not in seen:
                        seen.add(other)
                        others.append((other, mantra_id))
            if others:
                by_other = await self._store.passages_of_mantras([o for o, _ in others])
                sources = [(origin, by_other.get(o, [])) for o, origin in others]
                _take_in_turn(pool, limit, sources, user_language, score, mantra_arms)

        return [
            Candidate(
                passage=entry.passage,
                fused_score=entry.score,
                arms=sorted(entry.arms),
                reason=entry.reason,
            )
            for entry in pool.values()
        ]


def _take_in_turn(
    pool: dict[str, _PoolEntry],
    limit: int,
    sources: Sequence[tuple[str, Sequence[Passage]]],
    user_language: str,
    score: Mapping[str, float],
    mantra_arms: Mapping[str, set[str]],
) -> None:
    """Add passages to the pool one source at a time in turn, the user's language first in
    each, until the pool is full. A source is (the top mantra it counts for, its passages)."""
    queues = [
        (origin, [p for p in _language_first(passages, user_language) if p.passage_id not in pool])
        for origin, passages in sources
    ]
    while len(pool) < limit and any(queue for _, queue in queues):
        for origin, queue in queues:
            if queue and len(pool) < limit:
                passage = queue.pop(0)
                if passage.passage_id not in pool:
                    arms = set(mantra_arms.get(origin, set()))
                    pool[passage.passage_id] = _PoolEntry(
                        passage, "same_mantra", arms, score.get(origin, 0.0)
                    )


def _optional_int(value: object) -> int | None:
    """A setting that may be left out or null: None, or a whole number of at least 0."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | str):  # YAML `true` is no number
        raise ValueError(f"a pool limit must be a whole number, not {value!r}")
    number = int(value)
    if number < 0:
        raise ValueError(f"a pool limit cannot be negative: {number}")
    return number


def _language_first(passages: Sequence[Passage], language: str) -> list[Passage]:
    """The user's language first, each group in the order given."""
    return [p for p in passages if p.lang == language] + [p for p in passages if p.lang != language]
