"""Review: recent answers for the committee's reviewers, approving one, and visitor feedback.

Approving copies the points as shown from ``ops.ask_log`` into ``qa.approved_answers`` and
stores a vector of the question, so the next visitor who asks the same thing gets it as it is.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.core.ids import content_hash
from vedic.llm import Gateway
from vedic.search.vectors import PostgresVectorStore, VectorRow

_RECENT = text(
    """
    SELECT request_id, created_at, question, language, decision, answer, cost_usd
    FROM ops.ask_log
    WHERE decision IS NOT NULL AND (CAST(:decision AS text) IS NULL OR decision = :decision)
    ORDER BY created_at DESC
    LIMIT :limit
    """
)
_SOURCE = text(
    "SELECT question, language, answer, mantra_ids FROM ops.ask_log WHERE request_id = :rid"
)
_APPROVE = text(
    """
    INSERT INTO qa.approved_answers
        (question, language, answer, mantra_ids, source_request_id, approved_by)
    VALUES (:question, :language, CAST(:answer AS jsonb), :mantra_ids, :rid, :approved_by)
    RETURNING answer_id
    """
)
_FEEDBACK = text(
    """
    INSERT INTO ops.feedback (request_id, rating, reason, comment)
    SELECT :rid, :rating, :reason, :comment
    WHERE EXISTS (SELECT 1 FROM ops.ask_log WHERE request_id = :rid)
    """
)


@dataclass(frozen=True, slots=True)
class Approval:
    answer_id: int
    question: str


async def recent_answers(
    engine: AsyncEngine, *, limit: int = 50, decision: str | None = None
) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        rows = await connection.execute(_RECENT, {"limit": limit, "decision": decision})
        return [
            {
                "request_id": rid,
                "created_at": created.isoformat(),
                "question": question,
                "language": language,
                "decision": dec,
                "points": (answer or {}).get("points", []),
                "cost_usd": float(cost or 0),
            }
            for rid, created, question, language, dec, answer, cost in rows
        ]


async def approve(
    engine: AsyncEngine,
    gateway: Gateway,
    *,
    request_id: str,
    approved_by: str,
    question: str | None = None,
) -> Approval:
    """Approve the answer given to ``request_id``. ``question`` may restate the question."""
    async with engine.connect() as connection:
        row = (await connection.execute(_SOURCE, {"rid": request_id})).one_or_none()
    if row is None:
        raise LookupError(f"no question {request_id}")
    source_question, language, answer, mantra_ids = row
    points = (answer or {}).get("points", [])
    if not points:
        raise ValueError("only an answer with points can be approved")
    final_question = (question or source_question).strip()

    embed_role, _ = gateway.config.model_for("embed")
    [vector] = await gateway.embed([final_question], purpose="query", request_id=request_id)
    async with engine.begin() as connection:
        answer_id = (
            await connection.execute(
                _APPROVE,
                {
                    "question": final_question,
                    "language": language or "en",
                    "answer": json.dumps({"points": points}, ensure_ascii=False),
                    "mantra_ids": list(mantra_ids or []),
                    "rid": request_id,
                    "approved_by": approved_by,
                },
            )
        ).scalar_one()
    await PostgresVectorStore(engine).upsert(
        [
            VectorRow(
                kind="approved_question",
                item_id=str(answer_id),
                mantra_id=None,
                model=embed_role.model,
                text_hash=content_hash(final_question),
                vector=vector,
            )
        ]
    )
    return Approval(int(answer_id), final_question)


async def add_feedback(
    engine: AsyncEngine, *, request_id: str, rating: int, reason: str | None, comment: str | None
) -> bool:
    async with engine.begin() as connection:
        result = await connection.execute(
            _FEEDBACK,
            {"rid": request_id, "rating": rating, "reason": reason, "comment": comment},
        )
    return bool(result.rowcount)
