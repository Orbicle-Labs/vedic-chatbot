"""Where the gateway records each model call, and how it knows today's spend.

- `PostgresCallLog` writes ``ops.llm_calls``. The API and every server job use it, so the
  daily cap holds across all workers.
- `JsonlCallLog` appends to a file under ``vedic-local/work``. For a laptop with no database.
- `MemoryCallLog` keeps rows in memory. For tests.

A row holds counts, money and timing. Never text.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.llm.types import CallRecord


class CallLog(Protocol):
    async def record(self, call: CallRecord) -> None: ...

    async def spent_today_usd(self) -> float: ...


def _today_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


class MemoryCallLog:
    def __init__(self) -> None:
        self.calls: list[CallRecord] = []

    async def record(self, call: CallRecord) -> None:
        self.calls.append(call)

    async def spent_today_usd(self) -> float:
        start = _today_start()
        return sum(call.cost_usd for call in self.calls if call.created_at >= start)


class JsonlCallLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = asyncio.Lock()

    async def record(self, call: CallRecord) -> None:
        row = asdict(call)
        row["created_at"] = call.created_at.isoformat()
        async with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    async def spent_today_usd(self) -> float:
        if not self.path.exists():
            return 0.0
        start = _today_start()
        total = 0.0
        with self.path.open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                if datetime.fromisoformat(row["created_at"]) >= start:
                    total += float(row["cost_usd"])
        return total


_INSERT = text(
    """
    INSERT INTO ops.llm_calls (
        created_at, request_id, role, provider, model, model_id, prompt, status, error,
        items, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,
        tokens_estimated, cost_usd, latency_ms
    ) VALUES (
        :created_at, :request_id, :role, :provider, :model, :model_id, :prompt, :status, :error,
        :items, :input_tokens, :output_tokens, :cache_read_tokens, :cache_write_tokens,
        :tokens_estimated, :cost_usd, :latency_ms
    )
    """
)
_SPENT = text("SELECT coalesce(sum(cost_usd), 0) FROM ops.llm_calls WHERE created_at >= :start")


class PostgresCallLog:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def record(self, call: CallRecord) -> None:
        values = {
            "created_at": call.created_at,
            "request_id": call.request_id,
            "role": call.role,
            "provider": call.provider,
            "model": call.model,
            "model_id": call.model_id,
            "prompt": call.prompt,
            "status": call.status,
            "error": call.error,
            "items": call.items,
            "input_tokens": call.usage.input_tokens,
            "output_tokens": call.usage.output_tokens,
            "cache_read_tokens": call.usage.cache_read_tokens,
            "cache_write_tokens": call.usage.cache_write_tokens,
            "tokens_estimated": call.usage.estimated,
            "cost_usd": call.cost_usd,
            "latency_ms": call.latency_ms,
        }
        async with self.engine.begin() as connection:
            await connection.execute(_INSERT, values)

    async def spent_today_usd(self) -> float:
        async with self.engine.connect() as connection:
            result = await connection.execute(_SPENT, {"start": _today_start()})
            return float(result.scalar_one())
