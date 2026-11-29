"""Search scores, ported from the C2 benchmark (legacy/c2/common/score.py) to the new IDs.

A run gives, for each question, its ranked results best first. Each result names the mantra
and the record it came from. Two levels, as in C2:

    mantra  a hit is a result whose mantra is in the question's twin group: the right
            mantra, or the same mantra text in another Veda (EVALUATION.md, mantra recall)
    record  a hit is the record the question was written from (record recall)

Every measure uses the rank of the first hit: recall@k is a hit in the top k, MRR@10 is
1/rank, nDCG@10 is 1/log2(rank+1) with one relevant item. Groups are reported one by one and
as "all" over the generated groups. A group "real", when it comes, is never folded into "all".
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from vedic.evals.regression import GENERATED_GROUPS, RegressionQuestion

Level = Literal["mantra", "record"]
DEPTH = 20


@dataclass(frozen=True)
class Ranked:
    """One result of a search run, as the scorer needs it."""

    mantra_id: str
    record_id: str


@dataclass(frozen=True)
class Scores:
    group: str
    level: Level
    n: int
    recall_5: float
    recall_10: float
    recall_20: float
    mrr_10: float
    ndcg_10: float


def first_rank(
    question: RegressionQuestion,
    results: Sequence[Ranked],
    level: Level,
    twin_of: Mapping[str, str],
    depth: int = DEPTH,
) -> int | None:
    """The 1-based rank of the first hit within `depth`, or None.

    `twin_of` maps a mantra to its twin group. A mantra missing from it is its own group.
    """
    for rank, result in enumerate(results[:depth], start=1):
        if level == "record":
            hit = result.record_id == question.record_id
        else:
            hit = twin_of.get(result.mantra_id, result.mantra_id) == question.twin_group
        if hit:
            return rank
    return None


def measures(ranks: Sequence[int | None]) -> dict[str, float]:
    n = len(ranks)
    if n == 0:
        raise ValueError("no questions to score")
    hits = [rank for rank in ranks if rank is not None]
    return {
        "recall_5": sum(rank <= 5 for rank in hits) / n,
        "recall_10": sum(rank <= 10 for rank in hits) / n,
        "recall_20": sum(rank <= 20 for rank in hits) / n,
        "mrr_10": sum(1 / rank for rank in hits if rank <= 10) / n,
        "ndcg_10": sum(1 / math.log2(rank + 1) for rank in hits if rank <= 10) / n,
    }


def twin_map(questions: Sequence[RegressionQuestion]) -> dict[str, str]:
    """The twin groups the question set knows. A full table comes from session A's library."""
    return {q.mantra_id: q.twin_group for q in questions}


def score_run(
    questions: Sequence[RegressionQuestion],
    ranked: Mapping[str, Sequence[Ranked]],
    twin_of: Mapping[str, str] | None = None,
) -> list[Scores]:
    """Scores per question group and level, and "all" over the generated groups.

    A question with no results in `ranked` counts as a miss.
    """
    twins = dict(twin_map(questions)) if twin_of is None else dict(twin_of)
    rows: list[Scores] = []
    for level in ("mantra", "record"):
        ranks = {q.qid: first_rank(q, ranked.get(q.qid, ()), level, twins) for q in questions}
        groups = sorted({q.group for q in questions})
        parts = [(g, [q for q in questions if q.group == g]) for g in groups]
        parts.append(("all", [q for q in questions if q.group in GENERATED_GROUPS]))
        for name, members in parts:
            if not members:
                continue
            values = measures([ranks[q.qid] for q in members])
            rows.append(Scores(group=name, level=level, n=len(members), **values))
    return rows
