"""The retriever: arms in parallel on every question form, fusion at mantra level, then the pool.

ARCHITECTURE 7.3 and 7.4. The steps:

1. Every enabled arm of config/pipeline.yaml searches every question form at the same moment.
   An arm that fails is logged and left out; the others still count.
2. `fuse_mantras` ranks the mantras: per arm the best rank of any hit on a mantra, summed as
   weight / (k + rank). The top mantras go forward (12).
3. The pool, up to 80 passages:
   - the passages hit directly, mantra by mantra in fused order, best rank first;
   - then the other commentaries of the same mantras, the user's language first, taken one
     mantra at a time in turn, so the first mantra cannot fill the pool alone.
   The twin work and the same-text mantra (steps 2 and 4 of 7.4) are switched off in pipeline
   version 0 (`pool.add_twins`, `pool.add_group_mantras`) and come with task B2.3.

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


@dataclass(frozen=True)
class RetrieverSettings:
    weights: dict[str, float]  # enabled arms only
    k: dict[str, int]
    rrf_k: int = RRF_K
    top_mantras: int = 12
    max_passages: int = 80

    @classmethod
    def from_pipeline(cls, pipeline: Mapping[str, Any] | None = None) -> RetrieverSettings:
        config = dict(pipeline) if pipeline is not None else load_config("pipeline")
        arms = {name: spec for name, spec in config["arms"].items() if spec.get("enabled")}
        return cls(
            weights={name: float(spec["weight"]) for name, spec in arms.items()},
            k={name: int(spec["k"]) for name, spec in arms.items()},
            rrf_k=int(config["fusion"]["k"]),
            top_mantras=int(config["fusion"]["top_mantras"]),
            max_passages=int(config["pool"]["max_passages"]),
        )


Reason = Literal["hit", "twin", "same_mantra", "topic"]


@dataclass
class _PoolEntry:
    passage: Passage
    reason: Reason
    arms: set[str] = field(default_factory=set)


class PipelineRetriever:
    """The `Retriever` contract over any set of arms."""

    def __init__(
        self, arms: Sequence[SearchArm], store: PassageStore, settings: RetrieverSettings
    ) -> None:
        self._arms = [arm for arm in arms if arm.name in settings.weights]
        self._store = store
        self._settings = settings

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
                pool[passage_id] = _PoolEntry(found[passage_id], "hit", arms_of[passage_id])

        # 3. Other commentaries of the same mantras, one mantra at a time in turn.
        if len(pool) < limit:
            by_mantra = await self._store.passages_of_mantras([m.mantra_id for m in mantras])
            queues = [
                [
                    p
                    for p in _language_first(by_mantra.get(m.mantra_id, []), user_language)
                    if p.passage_id not in pool
                ]
                for m in mantras
            ]
            while len(pool) < limit and any(queues):
                for queue in queues:
                    if queue and len(pool) < limit:
                        passage = queue.pop(0)
                        if passage.passage_id not in pool:
                            arms = mantra_arms.get(passage.mantra_id, set())
                            pool[passage.passage_id] = _PoolEntry(passage, "same_mantra", arms)

        return [
            Candidate(
                passage=entry.passage,
                fused_score=score.get(entry.passage.mantra_id, 0.0),
                arms=sorted(entry.arms),
                reason=entry.reason,
            )
            for entry in pool.values()
        ]


def _language_first(passages: Sequence[Passage], language: str) -> list[Passage]:
    """The user's language first, each group in the order given."""
    return [p for p in passages if p.lang == language] + [p for p in passages if p.lang != language]
