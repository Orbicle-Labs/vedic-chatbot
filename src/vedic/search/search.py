"""Fused search: keyword ranks over mantra documents and vector ranks over records, per
query form, fused by reciprocal rank into one list of candidate mantras."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field

from vedic.core.config import SearchConfig
from vedic.llm import Gateway
from vedic.search.fusion import rrf, unique_in_order
from vedic.search.indexes import Indexes
from vedic.search.vectors import VectorStore


@dataclass(frozen=True, slots=True)
class Candidate:
    mantra_id: str
    score: float
    rank: int
    keyword_rank: int | None = None  # best rank in any keyword list
    vector_rank: int | None = None  # best rank in any vector list
    record_ids: tuple[str, ...] = field(default=())  # nearest records of this mantra, best first


@dataclass(frozen=True, slots=True)
class SearchResult:
    candidates: tuple[Candidate, ...]
    queries: tuple[str, ...]


async def search(
    queries: Sequence[str],
    *,
    indexes: Indexes,
    vectors: VectorStore | None,
    gateway: Gateway | None,
    config: SearchConfig,
    vector_model: str | None,
    request_id: str | None = None,
) -> SearchResult:
    """Search every query form. Without a vector store (or model) the search is keyword only."""
    forms = tuple(dict.fromkeys(q.strip() for q in queries if q and q.strip()))
    if not forms:
        return SearchResult((), ())

    keyword_lists = await asyncio.gather(
        *(asyncio.to_thread(indexes.mantra_docs.search, q, config.keyword_top_k) for q in forms)
    )
    rankings: list[list[str]] = [[hit.item_id for hit in hits] for hits in keyword_lists]
    keyword_best = _best_ranks(rankings)

    vector_best: dict[str, int] = {}
    records: dict[str, list[str]] = {}
    if vectors is not None and gateway is not None and vector_model:
        query_vectors = await gateway.embed(forms, purpose="query", request_id=request_id)
        hit_lists = await asyncio.gather(
            *(
                vectors.nearest(vector, model=vector_model, k=config.vector_top_k)
                for vector in query_vectors
            )
        )
        vector_rankings = []
        for hits in hit_lists:
            vector_rankings.append(unique_in_order([hit.mantra_id for hit in hits]))
            for hit in hits:
                if hit.mantra_id:
                    records.setdefault(hit.mantra_id, [])
                    if hit.item_id not in records[hit.mantra_id]:
                        records[hit.mantra_id].append(hit.item_id)
        vector_best = _best_ranks(vector_rankings)
        rankings += vector_rankings

    fused = rrf(rankings, k=config.rrf_k)[: config.candidates]
    return SearchResult(
        candidates=tuple(
            Candidate(
                mantra_id=mantra_id,
                score=score,
                rank=rank,
                keyword_rank=keyword_best.get(mantra_id),
                vector_rank=vector_best.get(mantra_id),
                record_ids=tuple(records.get(mantra_id, ())),
            )
            for rank, (mantra_id, score) in enumerate(fused, start=1)
        ),
        queries=forms,
    )


def _best_ranks(rankings: Sequence[Sequence[str]]) -> dict[str, int]:
    best: dict[str, int] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            if item not in best or rank < best[item]:
                best[item] = rank
    return best
