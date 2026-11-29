"""Answers approved by the committee (DB6), served as they are when a question matches.

A match needs both: the approved question is among the nearest by vector, and the
``approved_match`` step says the two questions ask the same thing.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.contracts import Point
from vedic.search.vectors import to_literal

MAX_DISTANCE = 0.35  # cosine distance; beyond this a match is not even checked


@dataclass(frozen=True, slots=True)
class ApprovedAnswer:
    answer_id: int
    question: str
    language: str
    points: tuple[Point, ...]
    mantra_ids: tuple[str, ...]
    distance: float


class ApprovedStore(Protocol):
    async def count(self) -> int: ...

    async def nearest(
        self, vector: Sequence[float], *, model: str, k: int = 3
    ) -> list[ApprovedAnswer]: ...


_COUNT = text("SELECT count(*) FROM qa.approved_answers WHERE active")
_NEAREST = text(
    """
    SELECT a.answer_id, a.question, a.language, a.answer, a.mantra_ids,
           v.vec <=> CAST(:vec AS halfvec) AS distance
    FROM kb.vectors v
    JOIN qa.approved_answers a ON a.answer_id::text = v.item_id
    WHERE v.kind = 'approved_question' AND v.model = :model AND a.active
    ORDER BY v.vec <=> CAST(:vec AS halfvec)
    LIMIT :k
    """
)


def points_from_json(answer: Any) -> tuple[Point, ...]:
    data = json.loads(answer) if isinstance(answer, str) else answer
    return tuple(Point.model_validate(point) for point in data.get("points", []))


class PostgresApprovedStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def count(self) -> int:
        async with self.engine.connect() as connection:
            return int((await connection.execute(_COUNT)).scalar_one())

    async def nearest(
        self, vector: Sequence[float], *, model: str, k: int = 3
    ) -> list[ApprovedAnswer]:
        async with self.engine.connect() as connection:
            rows = await connection.execute(
                _NEAREST, {"vec": to_literal(vector), "model": model, "k": k}
            )
            return [
                ApprovedAnswer(
                    answer_id=answer_id,
                    question=question,
                    language=language,
                    points=points_from_json(answer),
                    mantra_ids=tuple(mantra_ids or ()),
                    distance=float(distance),
                )
                for answer_id, question, language, answer, mantra_ids, distance in rows
                if float(distance) <= MAX_DISTANCE
            ]
