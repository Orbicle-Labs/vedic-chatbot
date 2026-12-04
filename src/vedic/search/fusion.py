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


def with_floor(
    ranked: Sequence[MantraScore], arms: Sequence[str], n: int, top: int, reserved: int
) -> list[MantraScore]:
    """The first `top` of `ranked`, changed so that each named arm's best `n` mantras are in
    it (E8b, #363). Not wired: E8b measures it first.

    `ranked` is the whole fused order, longer than `top`. A named arm's best mantras are those
    with its lowest `best_ranks`. One that fusion left below `top` is lifted, best fused first,
    into the place of the last mantra in the top that no named arm keeps. At most `reserved`
    mantras are lifted, and only places from `top - reserved` on change, so the first
    `top - reserved` never move. With the weights of E8, a mantra that only a keyword arm finds,
    even at rank 1, ranks below every mantra in the dense arm's top 50; this lets it in.
    """
    keep: set[str] = set()
    for arm in arms:
        found = sorted(
            (m for m in ranked if arm in m.best_ranks),
            key=lambda m: (m.best_ranks[arm], m.mantra_id),
        )
        keep.update(m.mantra_id for m in found[:n])
    chosen = list(ranked[:top])
    first_free = max(top - reserved, 0)
    lifted: list[MantraScore] = []
    for mantra in ranked[top:]:
        if len(lifted) == reserved:
            break
        if mantra.mantra_id not in keep:
            continue
        spot = next(
            (
                i
                for i in range(len(chosen) - 1, first_free - 1, -1)
                if chosen[i].mantra_id not in keep
            ),
            None,
        )
        if spot is None:
            break
        del chosen[spot]
        lifted.append(mantra)
    return chosen + lifted
