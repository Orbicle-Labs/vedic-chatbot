"""The review API's admin tokens (task D2.5).

The keys file holds `VEDIC_ADMIN_TOKENS=label:token,label:token`. A request names its token in
`Authorization: Bearer <token>`. The token is compared with every stored one in constant time
(`hmac.compare_digest`), so the time taken tells nothing about how much of it was right. The
label names the reviewer in the review log; the token is never logged, shown or put in an
error, and neither is a malformed pair: only how many were skipped.

Failed attempts are counted per address in a sliding window, so a guessing loop is stopped:
after `FAILURES_PER_WINDOW` failures in `WINDOW_S` seconds, the address gets 429 until the
window has passed, even with a right token.
"""

from __future__ import annotations

import hmac
import time
from collections import deque
from collections.abc import Callable, Mapping

import structlog

log = structlog.get_logger("vedic.guard")

FAILURES_PER_WINDOW = 10
WINDOW_S = 600.0
MAX_LABEL = 40


def parse_tokens(value: str | None) -> dict[str, str]:
    """token -> label. A pair with no colon, an empty label or token, or a label that is
    too long is skipped; the log says how many, and never which."""
    tokens: dict[str, str] = {}
    skipped = 0
    for pair in (value or "").split(","):
        if not pair.strip():
            continue
        label, sep, token = pair.partition(":")
        label, token = label.strip(), token.strip()
        if not sep or not label or not token or len(label) > MAX_LABEL:
            skipped += 1
            continue
        tokens[token] = label
    if skipped:
        log.warning("admin_tokens_skipped", count=skipped)
    return tokens


def reviewer_for(header: str | None, tokens: Mapping[str, str]) -> str | None:
    """The label for a request's bearer token, or None. Every stored token is compared, so
    a match takes as long as a miss."""
    if not header or not header.startswith("Bearer "):
        return None
    given = header.removeprefix("Bearer ").strip().encode("utf-8")
    found: str | None = None
    for token, label in tokens.items():
        if hmac.compare_digest(given, token.encode("utf-8")) and found is None:
            found = label
    return found


class FailedAttempts:
    """Failed token checks per address, in a sliding window.

    Only an address with a failure inside the window is held. Asking whether an address is
    blocked keeps nothing, and an address whose failures have all left the window is dropped,
    by its own next request or by the sweep a later failure runs. Before 2 Dec every address
    that ever reached a review route was held for as long as the process lived."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._seen: dict[str, deque[float]] = {}
        self._swept = clock()

    def _recent(self, address: str, now: float) -> deque[float]:
        times = self._seen.get(address)
        if times is None:
            return deque()
        while times and now - times[0] >= WINDOW_S:
            times.popleft()
        if not times:
            del self._seen[address]
            return deque()
        return times

    def blocked(self, address: str) -> bool:
        return len(self._recent(address, self._clock())) >= FAILURES_PER_WINDOW

    def failed(self, address: str) -> None:
        now = self._clock()
        if now - self._swept >= WINDOW_S:  # at most once a window: forget who has stopped
            self._swept = now
            for seen in list(self._seen):
                self._recent(seen, now)
        self._recent(address, now)
        self._seen.setdefault(address, deque()).append(now)

    def __len__(self) -> int:
        """How many addresses are held: for tests and for a memory check."""
        return len(self._seen)
