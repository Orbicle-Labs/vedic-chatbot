"""The question log (``ops.ask_log``, DB5): one row per question.

The row is opened when the question arrives, so rate limits count questions still being
answered, and closed with the decision, the points as shown, the models used, timings and
cost. The visitor's IP address is never stored: only a hash that changes every day.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.answer.pipeline import Trace
from vedic.core.text import SENTENCE_RULE_VERSION


def hash_ip(ip: str | None, salt: str = "") -> str | None:
    """A daily hash: enough to count one visitor's questions today, not to follow them."""
    if not ip:
        return None
    day = datetime.now(UTC).date().isoformat()
    return hashlib.sha256(f"{salt}\x1f{day}\x1f{ip}".encode()).hexdigest()[:24]


_OPEN = text(
    """
    INSERT INTO ops.ask_log (request_id, session_id, ip_hash, question)
    VALUES (:request_id, :session_id, :ip_hash, :question)
    """
)
_CLOSE = text(
    """
    UPDATE ops.ask_log SET
        language = :language,
        decision = :decision,
        pipeline_version = :pipeline_version,
        sentence_rule = :sentence_rule,
        models = CAST(:models AS jsonb),
        mantra_ids = :mantra_ids,
        answer = CAST(:answer AS jsonb),
        timings = CAST(:timings AS jsonb),
        cost_usd = (
            SELECT coalesce(sum(cost_usd), 0) FROM ops.llm_calls WHERE request_id = :request_id
        ),
        error = :error
    WHERE request_id = :request_id
    """
)


async def open_row(
    engine: AsyncEngine,
    *,
    request_id: str,
    question: str,
    session_id: str | None,
    ip_hash: str | None,
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            _OPEN,
            {
                "request_id": request_id,
                "session_id": session_id,
                "ip_hash": ip_hash,
                "question": question,
            },
        )


def answer_json(trace: Trace) -> dict[str, Any]:
    """What was shown, plus what the pipeline did, for review and evaluation."""
    return {
        "points": [point.model_dump(mode="json") for point in trace.points],
        "resolution": trace.resolution,
        "plan": trace.plan.model_dump(mode="json") if trace.plan else None,
        "queries": trace.queries,
        "candidates": trace.candidates,
        "kept": trace.kept,
        "can_answer": trace.can_answer,
        "read_tokens": trace.read_tokens,
        "writer_header": trace.header,
        "drafts": [
            {
                "claim": d.claim,
                "ids": list(d.ids),
                "code_ok": d.code_ok,
                "supported": d.supported,
                "reason": d.reason,
            }
            for d in trace.drafts
        ],
        "approved_answer_id": trace.approved_answer_id,
    }


async def close_row(
    engine: AsyncEngine, trace: Trace, *, models: dict[str, str], pipeline_version: int
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            _CLOSE,
            {
                "request_id": trace.request_id,
                "language": trace.language,
                "decision": trace.decision.value if trace.decision else None,
                "pipeline_version": pipeline_version,
                "sentence_rule": SENTENCE_RULE_VERSION,
                "models": json.dumps(models),
                "mantra_ids": trace.kept,
                "answer": json.dumps(answer_json(trace), ensure_ascii=False),
                "timings": json.dumps(trace.timings_ms),
                "error": trace.error,
            },
        )
