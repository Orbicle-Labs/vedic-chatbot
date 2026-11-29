"""Vectors in Postgres (``kb.vectors``, pgvector halfvec with an HNSW index)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


@dataclass(frozen=True, slots=True)
class VectorHit:
    item_id: str
    mantra_id: str | None
    distance: float
    rank: int


@dataclass(frozen=True, slots=True)
class VectorRow:
    kind: str
    item_id: str
    mantra_id: str | None
    model: str
    text_hash: str
    vector: list[float]


class VectorStore(Protocol):
    async def nearest(
        self, vector: Sequence[float], *, model: str, k: int, kind: str = "record"
    ) -> list[VectorHit]: ...


def to_literal(vector: Sequence[float]) -> str:
    """The text form pgvector reads: ``[0.1,0.2,...]``."""
    return "[" + ",".join(f"{value:.6g}" for value in vector) + "]"


_NEAREST = text(
    """
    SELECT item_id, mantra_id, vec <=> CAST(:vec AS halfvec) AS distance
    FROM kb.vectors
    WHERE model = :model AND kind = :kind
    ORDER BY vec <=> CAST(:vec AS halfvec)
    LIMIT :k
    """
)
_UPSERT = text(
    """
    INSERT INTO kb.vectors (kind, item_id, mantra_id, model, text_hash, vec)
    VALUES (:kind, :item_id, :mantra_id, :model, :text_hash, CAST(:vec AS halfvec))
    ON CONFLICT (kind, item_id, model) DO UPDATE
    SET mantra_id = excluded.mantra_id, text_hash = excluded.text_hash, vec = excluded.vec,
        created_at = now()
    """
)


class PostgresVectorStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def nearest(
        self, vector: Sequence[float], *, model: str, k: int, kind: str = "record"
    ) -> list[VectorHit]:
        async with self.engine.begin() as connection:
            # Let the HNSW scan return k rows even after the model and kind filter.
            await connection.execute(text(f"SET LOCAL hnsw.ef_search = {max(40, 2 * int(k))}"))
            await connection.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
            rows = await connection.execute(
                _NEAREST, {"vec": to_literal(vector), "model": model, "kind": kind, "k": k}
            )
            hits = [
                VectorHit(item_id, mantra_id, float(distance), rank)
                for rank, (item_id, mantra_id, distance) in enumerate(rows, start=1)
            ]
        # relaxed_order may return rows slightly out of order; restore it.
        hits.sort(key=lambda hit: hit.distance)
        return [VectorHit(h.item_id, h.mantra_id, h.distance, i) for i, h in enumerate(hits, 1)]

    async def upsert(self, rows: Sequence[VectorRow]) -> None:
        if not rows:
            return
        async with self.engine.begin() as connection:
            await connection.execute(
                _UPSERT,
                [
                    {
                        "kind": row.kind,
                        "item_id": row.item_id,
                        "mantra_id": row.mantra_id,
                        "model": row.model,
                        "text_hash": row.text_hash,
                        "vec": to_literal(row.vector),
                    }
                    for row in rows
                ],
            )
