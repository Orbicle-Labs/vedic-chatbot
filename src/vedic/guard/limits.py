"""Rate limits on questions (task D2.4, ARCHITECTURE 11): per address and per session.

The limits are in config/app.yaml under `rate_limits`. A question over a limit gets HTTP 429
with a message key for the page and a Retry-After header, and costs nothing: it never reaches
the pipeline. The windows slide: a question counts for exactly one minute, or one day.

Addresses are never kept or logged as they are. Each is hashed with a salt made when the
process starts (`logging.hash_ip` in config/app.yaml), so the counts cannot be turned back into
addresses, not even from a memory dump of another day.

The counts live in this process's memory, which is right for one API process on one server.
More processes would need a shared store; ARCHITECTURE 12 plans one.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from vedic.core.config import load_config

MINUTE_S = 60
DAY_S = 24 * 60 * 60


@dataclass(frozen=True)
class Limits:
    per_ip_per_minute: int
    per_ip_per_day: int
    per_session_per_minute: int

    @classmethod
    def from_config(cls, config: Mapping[str, Any] | None = None) -> Limits:
        section = (config if config is not None else load_config("app"))["rate_limits"]
        values = {name: int(section[name]) for name in cls.__dataclass_fields__}
        if any(value <= 0 for value in values.values()):
            raise ValueError("every rate limit must be above 0")
        return cls(**values)


@dataclass(frozen=True)
class Refusal:
    """Why a question was refused, for the page, and when to try again."""

    message_key: str  # limits.address_minute, limits.address_day or limits.session_minute
    retry_after_s: int


class RateLimiter:
    """Counts questions in sliding windows. `clock` is seconds, monotonic; tests hand in one."""

    def __init__(
        self,
        limits: Limits,
        *,
        clock: Callable[[], float] = time.monotonic,
        salt: bytes | None = None,
    ) -> None:
        self.limits = limits
        self._clock = clock
        self._salt = salt if salt is not None else secrets.token_bytes(16)
        self._hits: dict[str, deque[float]] = {}

    def address_key(self, address: str) -> str:
        """The address as it is counted and logged: a salted hash, never the address."""
        return hashlib.sha256(self._salt + address.encode("utf-8")).hexdigest()[:16]

    def check(self, address: str, session: str) -> Refusal | None:
        """Count one question, or refuse it. A refused question is not counted."""
        now = self._clock()
        who = self.address_key(address)
        windows = (
            (f"a:{who}:m", MINUTE_S, self.limits.per_ip_per_minute, "limits.address_minute"),
            (f"a:{who}:d", DAY_S, self.limits.per_ip_per_day, "limits.address_day"),
            (
                f"s:{session}:m",
                MINUTE_S,
                self.limits.per_session_per_minute,
                "limits.session_minute",
            ),
        )
        for key, span, cap, message_key in windows:
            hits = self._recent(key, span, now)
            if len(hits) >= cap:
                return Refusal(message_key, max(1, int(hits[0] + span - now) + 1))
        for key, _, _, _ in windows:
            self._hits.setdefault(key, deque()).append(now)
        return None

    def _recent(self, key: str, span: int, now: float) -> deque[float]:
        hits = self._hits.get(key)
        if hits is None:
            return deque()
        while hits and hits[0] <= now - span:
            hits.popleft()
        if not hits:
            del self._hits[key]  # an idle key leaves no trace
            return deque()
        return hits

    def __len__(self) -> int:
        """How many windows hold a count: for tests and for a memory check."""
        return len(self._hits)
