"""Search recall on ``regression360``: is the gold mantra (or one with the same text) in the
top k candidates? Reported by question group, for one search setup at a time.

Setups:
    keyword        the question as typed, keyword search only (no cost)
    fused          the question as typed, keywords and vectors (embedding cost only)
    fused-plan     the plan's query forms, keywords and vectors (Haiku plus embeddings)
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from vedic.answer.pipeline import Services
from vedic.answer.steps import plan_question, query_forms
from vedic.search.search import search

from .sets import Question

Setup = Literal["keyword", "fused", "fused-plan"]
KS = (1, 5, 10, 30)


@dataclass(frozen=True, slots=True)
class SearchOutcome:
    qid: str
    group: str
    rank: int | None  # rank of the first candidate in the gold group, or None


async def run_search_eval(
    questions: Sequence[Question],
    services: Services,
    setup: Setup,
    *,
    concurrency: int = 4,
    progress: Callable[[int, int], None] | None = None,
) -> list[SearchOutcome]:
    gate = asyncio.Semaphore(concurrency)
    outcomes: list[SearchOutcome] = []
    use_vectors = setup != "keyword"

    async def one(question: Question) -> None:
        async with gate:
            forms = [question.question]
            if setup == "fused-plan":
                plan, _ = await plan_question(
                    question.question, [], gateway=services.gateway, request_id=question.qid
                )
                forms = query_forms(plan, question.question)
            result = await search(
                forms,
                indexes=services.indexes,
                vectors=services.vectors if use_vectors else None,
                gateway=services.gateway if use_vectors else None,
                config=services.pipeline.search,
                vector_model=services.vector_model if use_vectors else None,
                request_id=question.qid,
            )
            gold = question.gold_group or (question.mantra_ids[0] if question.mantra_ids else "")
            rank = None
            for candidate in result.candidates:
                info = services.indexes.mantras.get(candidate.mantra_id)
                group = info.group if info else candidate.mantra_id
                if group == gold or candidate.mantra_id in question.mantra_ids:
                    rank = candidate.rank
                    break
            outcomes.append(SearchOutcome(question.qid, question.group, rank))
            if progress:
                progress(len(outcomes), len(questions))

    await asyncio.gather(*(one(q) for q in questions))
    return sorted(outcomes, key=lambda o: o.qid)


def recall_table(outcomes: Sequence[SearchOutcome]) -> dict[str, dict[str, float]]:
    groups: dict[str, list[SearchOutcome]] = defaultdict(list)
    for outcome in outcomes:
        groups["all"].append(outcome)
        groups[outcome.group or "none"].append(outcome)
    return {
        group: {
            f"R@{k}": round(sum(1 for o in items if o.rank and o.rank <= k) / len(items), 3)
            for k in KS
        }
        | {"n": float(len(items))}
        for group, items in sorted(groups.items())
    }


def wins_and_losses(
    before: Sequence[SearchOutcome], after: Sequence[SearchOutcome], k: int = 10
) -> tuple[int, int]:
    """Questions found at k only after the change, and only before it."""
    old = {o.qid: bool(o.rank and o.rank <= k) for o in before}
    new = {o.qid: bool(o.rank and o.rank <= k) for o in after}
    wins = sum(1 for q, hit in new.items() if hit and not old.get(q, False))
    losses = sum(1 for q, hit in old.items() if hit and not new.get(q, False))
    return wins, losses
