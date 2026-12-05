"""Retries with back-off, for every provider.

Only a timeout, a rate limit, an overload or a dropped connection is retried. A refusal, a bad
request or any other error is not. The caller checks the daily cap before every attempt and logs
every attempt.

A dropped connection (no reply at all, no status, no provider request ID) is logged as an error,
as before, and asked again (`Failure.dropped`). The full run of 5 Dec lost q3016 and q3017 to two
such drops on this side of the line, while calls beside them went through; the Anthropic SDK
retries one by default too. A batch submission does not ask again (`no_resend`): a batch that
lost its connection may still have been made, and a second would be paid unseen.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Literal

from vedic.llm.errors import ProviderError

FailureStatus = Literal["timeout", "rate_limit", "overloaded", "error"]
RETRYABLE: frozenset[str] = frozenset({"timeout", "rate_limit", "overloaded"})

ATTEMPTS = 3
BASE_DELAY_S = 1.0
MAX_DELAY_S = 30.0


@dataclass(frozen=True)
class Patience:
    """How long a caller waits out a rate limit. A visitor's question keeps the short default.
    A bulk job, such as an embedding run, waits out a per-minute quota: a call that gives up
    there loses the work its run has not saved yet (B1.1, 30 Nov)."""

    attempts: int = ATTEMPTS
    base_s: float = BASE_DELAY_S
    max_s: float = MAX_DELAY_S


BULK = Patience(attempts=6, base_s=5.0, max_s=60.0)  # waits about 2.5 minutes in all


@dataclass(frozen=True)
class Failure:
    """A provider failure, sorted. `detail` is an error class and status code, never text."""

    status: FailureStatus
    detail: str
    retry_after_s: float | None = None
    dropped: bool = False  # the connection failed with no reply: logged as an error, asked again

    @property
    def retryable(self) -> bool:
        return self.status in RETRYABLE or self.dropped


def no_resend(
    classify: Callable[[Exception], Failure | None],
) -> Callable[[Exception], Failure | None]:
    """The same sorting, but a dropped connection is not asked again: for a batch submission,
    which may have been made before the connection dropped."""

    def sort(error: Exception) -> Failure | None:
        failure = classify(error)
        return replace(failure, dropped=False) if failure is not None else None

    return sort


@dataclass(frozen=True)
class Attempted[T]:
    value: T
    attempt: int
    duration_ms: int


def backoff_s(attempt: int, failure: Failure, patience: Patience | None = None) -> float:
    """Wait before the next attempt: the provider's retry-after if it gave one, else exponential
    back-off with jitter. A rate limit waits by `patience`; every other failure by the default."""
    chosen = patience if patience is not None and failure.status == "rate_limit" else Patience()
    if failure.retry_after_s is not None:
        return min(max(failure.retry_after_s, 0.0), chosen.max_s)
    delay = min(chosen.max_s, chosen.base_s * 2.0 ** (attempt - 1))
    return delay + random.uniform(0, chosen.base_s / 2)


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
    patience: Patience | None = None,
) -> Attempted[T]:
    """Run `send` until it succeeds, fails for good, or runs out of attempts.

    `before_attempt` runs before every attempt and raises to stop (the spend cap check).
    `log_failure` gets the attempt number, the failure and the time it took.
    An exception that `classify` does not know is logged and raised as it is.
    `patience`, for a bulk job, gives a rate limit more attempts and longer waits.
    """
    most = max(attempts, patience.attempts) if patience is not None else attempts
    for attempt in range(1, most + 1):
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
            allowed = most if failure.status == "rate_limit" else attempts
            if not failure.retryable or attempt >= allowed:
                raise ProviderError(failure.status, failure.detail) from error
            await sleep(backoff_s(attempt, failure, patience))
            continue
        return Attempted(value=value, attempt=attempt, duration_ms=elapsed_ms(started))
    raise AssertionError("with_retries needs at least one attempt")
