"""Reciprocal rank fusion, ported from the C2 benchmark (legacy/c2/common/fusion.py).

`rrf` fuses ranked lists of IDs, as C2 did.

`fuse_mantras` is the fusion of ARCHITECTURE 7.3. Every hit names its mantra. For each mantra
and each arm, only the best rank of any hit counts, across all three question forms. A mantra's
score is the sum over arms of `weight / (k + best rank)`. The top mantras go forward to the pool.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from pydantic import Field

from vedic.contracts.models import Frozen, Hit

RRF_K = 60


class MantraScore(Frozen):
    """One mantra after fusion. `best_ranks` gives, for each arm that hit it, its best rank."""

    mantra_id: str
    score: float
    best_ranks: dict[str, int] = Field(default_factory=dict)


def rrf(
    rankings: Sequence[Sequence[str]],
    k: int = RRF_K,
    top: int = 100,
    weights: Sequence[float] | None = None,
) -> list[str]:
    """Fuse ranked lists of IDs, each best first.

    score(id) = sum over lists of weight / (k + rank), with ranks counted from 1.
    Ties are broken by ID, so the order is the same on every run.
    """
    if weights is None:
        weights = [1.0] * len(rankings)
    if len(weights) != len(rankings):
        raise ValueError(f"{len(weights)} weights for {len(rankings)} rankings")
    score: dict[str, float] = {}
    for weight, ids in zip(weights, rankings, strict=True):
        for rank, item in enumerate(ids, 1):
            score[item] = score.get(item, 0.0) + weight / (k + rank)
    ordered = sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))
    return [item for item, _ in ordered[:top]]


def fuse_mantras(
    hits: Iterable[Hit],
    weights: Mapping[str, float],
    k: int = RRF_K,
    top: int = 12,
) -> list[MantraScore]:
    """Rank mantras by reciprocal rank fusion over arms, best first.

    `weights` holds the weight of every arm that may send hits. A hit from an arm with no
    weight is an error, because it means the code and config/pipeline.yaml disagree.
    Ties are broken by mantra ID, and the result does not depend on the order of the hits.
    """
    best: dict[str, dict[str, int]] = {}
    for hit in hits:
        if hit.arm not in weights:
            raise ValueError(f"no weight for arm {hit.arm!r}")
        ranks = best.setdefault(hit.mantra_id, {})
        ranks[hit.arm] = min(hit.rank, ranks.get(hit.arm, hit.rank))

    scores = {
        mantra_id: sum(weights[arm] / (k + rank) for arm, rank in sorted(ranks.items()))
        for mantra_id, ranks in best.items()
    }
    order = sorted(scores, key=lambda mantra_id: (-scores[mantra_id], mantra_id))[:top]
    return [
        MantraScore(
            mantra_id=mantra_id,
            score=scores[mantra_id],
            best_ranks=dict(sorted(best[mantra_id].items())),
        )
        for mantra_id in order
    ]
