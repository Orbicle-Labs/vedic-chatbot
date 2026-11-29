"""Retries with back-off, for every provider.

Only a timeout, a rate limit or an overload is retried. A refusal, a bad request or any other
error is not. The caller checks the daily cap before every attempt and logs every attempt.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from vedic.llm.errors import ProviderError

FailureStatus = Literal["timeout", "rate_limit", "overloaded", "error"]
RETRYABLE: frozenset[str] = frozenset({"timeout", "rate_limit", "overloaded"})

ATTEMPTS = 3
BASE_DELAY_S = 1.0
MAX_DELAY_S = 30.0


@dataclass(frozen=True)
class Failure:
    """A provider failure, sorted. `detail` is an error class and status code, never text."""

    status: FailureStatus
    detail: str
    retry_after_s: float | None = None

    @property
    def retryable(self) -> bool:
        return self.status in RETRYABLE


@dataclass(frozen=True)
class Attempted[T]:
    value: T
    attempt: int
    duration_ms: int


def backoff_s(attempt: int, failure: Failure) -> float:
    """Wait before the next attempt: the provider's retry-after if it gave one, else exponential
    back-off with jitter."""
    if failure.retry_after_s is not None:
        return min(max(failure.retry_after_s, 0.0), MAX_DELAY_S)
    delay = min(MAX_DELAY_S, BASE_DELAY_S * 2.0 ** (attempt - 1))
    return delay + random.uniform(0, BASE_DELAY_S / 2)


def elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


async def with_retries[T](
    send: Callable[[], Awaitable[T]],
    *,
    classify: Callable[[Exception], Failure | None],
    before_attempt: Callable[[int], None],
    log_failure: Callable[[int, Failure, int], None],
    attempts: int = ATTEMPTS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Attempted[T]:
    """Run `send` until it succeeds, fails for good, or runs out of attempts.

    `before_attempt` runs before every attempt and raises to stop (the spend cap check).
    `log_failure` gets the attempt number, the failure and the time it took.
    An exception that `classify` does not know is logged and raised as it is.
    """
    for attempt in range(1, attempts + 1):
        before_attempt(attempt)
        started = time.perf_counter()
        try:
            value = await send()
        except asyncio.CancelledError:
            # A caller's own time limit (asyncio.wait_for) cancels the request mid-flight. It
            # may already be billed, so the attempt is logged before the cancel goes on.
            log_failure(attempt, Failure("error", "Cancelled"), elapsed_ms(started))
            raise
        except Exception as error:
            failure = classify(error)
            took = elapsed_ms(started)
            if failure is None:
                log_failure(attempt, Failure("error", type(error).__name__), took)
                raise
            log_failure(attempt, failure, took)
            if not failure.retryable or attempt == attempts:
                raise ProviderError(failure.status, failure.detail) from error
            await sleep(backoff_s(attempt, failure))
            continue
        return Attempted(value=value, attempt=attempt, duration_ms=elapsed_ms(started))
    raise AssertionError("with_retries needs at least one attempt")
