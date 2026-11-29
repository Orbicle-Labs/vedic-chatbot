"""Before a question is answered: the operating mode and the visitor's rate limit.

Both read Postgres, so every worker sees the same state.
"""

from __future__ import annotations

import time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic.core.config import RateLimits

_MODE = text("SELECT value FROM ops.flags WHERE key = 'mode'")
_SET_MODE = text(
    """
    INSERT INTO ops.flags (key, value) VALUES ('mode', :mode)
    ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = now()
    """
)
_COUNTS = text(
    """
    SELECT count(*) FILTER (WHERE created_at > now() - interval '1 minute'),
           count(*)
    FROM ops.ask_log
    WHERE ip_hash = :ip_hash AND created_at > now() - interval '1 day'
    """
)


class ModeCache:
    """The operating mode (normal, approved_only, off), read at most every few seconds."""

    def __init__(self, engine: AsyncEngine, ttl_s: float = 5.0) -> None:
        self.engine = engine
        self.ttl_s = ttl_s
        self._value = "normal"
        self._read_at = 0.0

    async def get(self) -> str:
        if time.monotonic() - self._read_at > self.ttl_s:
            async with self.engine.connect() as connection:
                value = (await connection.execute(_MODE)).scalar_one_or_none()
            self._value = str(value or "normal")
            self._read_at = time.monotonic()
        return self._value

    async def set(self, mode: str) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(_SET_MODE, {"mode": mode})
        self._read_at = 0.0


async def over_limit(engine: AsyncEngine, ip_hash: str | None, limits: RateLimits) -> bool:
    if ip_hash is None:
        return False
    async with engine.connect() as connection:
        minute, day = (await connection.execute(_COUNTS, {"ip_hash": ip_hash})).one()
    return int(minute) >= limits.per_ip_per_minute or int(day) >= limits.per_ip_per_day
