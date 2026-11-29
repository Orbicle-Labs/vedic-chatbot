"""Reciprocal rank fusion: ``score(id) = sum(weight / (k + rank))`` over ranked lists."""

from __future__ import annotations

from collections.abc import Sequence


def rrf(
    rankings: Sequence[Sequence[str]], *, k: int = 60, weights: Sequence[float] | None = None
) -> list[tuple[str, float]]:
    """Fuse ranked lists of ids (best first). Ties break by id, so the order is stable."""
    weights = weights or [1.0] * len(rankings)
    if len(weights) != len(rankings):
        raise ValueError("one weight per ranking")
    scores: dict[str, float] = {}
    for weight, ranking in zip(weights, rankings, strict=True):
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + weight / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


def unique_in_order(items: Sequence[str | None]) -> list[str]:
    """First occurrence of each id, dropping empties. Record hits become a mantra ranking."""
    return [item for item in dict.fromkeys(items) if item]
