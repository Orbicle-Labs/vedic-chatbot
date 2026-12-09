"""Rate limits on questions (task D2.4, ARCHITECTURE 11): per address and per session.

The limits are in config/app.yaml under `rate_limits`. A question over a limit gets HTTP 429
with a message key for the page and a Retry-After header, and costs nothing: it never reaches
the pipeline. The windows slide: a question counts for exactly one minute, or one day.

A limit of null is no limit: its window is neither checked nor counted (the lead, 9 Dec: the
prototype goes to the society with no limit that can hinder a question). The switch stays, so a
figure can be set again. A figure of 0 or below, or a missing key, is refused as a typo.
The page's reports have a block of their own, `report_limits`, and stay limited: a report is
not a question, and an open write route would let a script fill the review screen.

Addresses are never kept or logged as they are. Each is hashed with a salt made when the
process starts (`logging.hash_ip` in config/app.yaml), so the counts cannot be turned back into
addresses, not even from a memory dump of another day.

The counts live in this process's memory, which is right for one API process on one server.
More processes would need a shared store; ARCHITECTURE 12 plans one.

A window is forgotten once its last question has left it, whether or not its visitor ever
comes back: a sweep runs at most once a minute, on a question, and drops every window that
has gone empty. Without it each visitor left three windows behind for as long as the process
lived, and each new session one more (the audit of 2 Dec: 3,000 windows from 1,000 visitors
who had all left). A window that still holds a question inside its minute or its day is kept
as it is, so a sweep never gives anyone a question back.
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
SWEEP_S = MINUTE_S  # how often, at most, every window is looked at and the empty ones dropped
QUESTIONS = "rate_limits"  # config/app.yaml's block for POST /v1/ask
REPORTS = "report_limits"  # its block for POST /v1/report: a write route, kept limited (Brain)


@dataclass(frozen=True)
class Limits:
    """Questions allowed in each window. None: no limit, the window is not kept at all."""

    per_ip_per_minute: int | None
    per_ip_per_day: int | None
    per_session_per_minute: int | None

    @classmethod
    def from_config(
        cls, config: Mapping[str, Any] | None = None, *, section: str = QUESTIONS
    ) -> Limits:
        """The limits of one block of config/app.yaml: `rate_limits` for questions, or
        `report_limits` for the page's reports."""
        block = (config if config is not None else load_config("app"))[section]
        values = {name: _limit(section, name, block) for name in cls.__dataclass_fields__}
        return cls(**values)


def _limit(section: str, name: str, block: Mapping[str, Any]) -> int | None:
    """One limit: a whole number above 0, or null for none. A missing key is refused, so a
    limit is never dropped by a slip of the file."""
    if name not in block:
        raise ValueError(f"{section}.{name} is missing: give a number above 0, or null")
    value = block[name]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{section}.{name} must be above 0, or null for no limit")
    return value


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
        self._spans: dict[str, int] = {}  # each window's length, for the sweep
        self._swept = clock()

    def address_key(self, address: str) -> str:
        """The address as it is counted and logged: a salted hash, never the address."""
        return hashlib.sha256(self._salt + address.encode("utf-8")).hexdigest()[:16]

    def check(self, address: str, session: str) -> Refusal | None:
        """Count one question, or refuse it. A refused question is not counted."""
        now = self._clock()
        self._sweep(now)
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
        kept = [window for window in windows if window[2] is not None]  # None: no limit
        for key, span, cap, message_key in kept:
            hits = self._recent(key, span, now)
            if cap is not None and len(hits) >= cap:
                return Refusal(message_key, max(1, int(hits[0] + span - now) + 1))
        for key, span, _, _ in kept:
            self._hits.setdefault(key, deque()).append(now)
            self._spans[key] = span
        return None

    def _recent(self, key: str, span: int, now: float) -> deque[float]:
        hits = self._hits.get(key)
        if hits is None:
            return deque()
        while hits and hits[0] <= now - span:
            hits.popleft()
        if not hits:
            self._forget(key)  # an idle key leaves no trace
            return deque()
        return hits

    def _forget(self, key: str) -> None:
        del self._hits[key]
        self._spans.pop(key, None)

    def _sweep(self, now: float) -> None:
        """At most once in `SWEEP_S`: drop the questions that have left their window, and every
        window that is then empty. A visitor who never comes back is forgotten here."""
        if now - self._swept < SWEEP_S:
            return
        self._swept = now
        for key in list(self._hits):
            self._recent(key, self._spans.get(key, DAY_S), now)

    def __len__(self) -> int:
        """How many windows hold a count: for tests and for a memory check."""
        return len(self._hits)
