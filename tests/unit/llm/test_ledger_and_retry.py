from __future__ import annotations

from pathlib import Path

import pytest

from vedic.llm import ledger
from vedic.llm.errors import ProviderError, SpendCapReached
from vedic.llm.ledger import CallRecord
from vedic.llm.retry import Failure, backoff_s, no_resend, with_retries


def _record(day: str = "2026-11-29", cost: float = 0.001, call_id: str = "c1") -> CallRecord:
    return CallRecord(
        ts=f"{day}T10:00:00.000+00:00",
        day=day,
        call_id=call_id,
        attempt=1,
        provider="anthropic",
        model="model-h",
        status="ok",
        cost_usd=cost,
    )


def test_each_record_is_one_line(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    ledger.append(_record(call_id="a"), path)
    ledger.append(_record(call_id="b"), path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert [record.call_id for record in ledger.read(path)[0]] == ["a", "b"]


def test_a_broken_last_line_is_skipped_and_the_next_record_starts_on_a_new_line(
    tmp_path: Path,
) -> None:
    path = tmp_path / "log.jsonl"
    ledger.append(_record(call_id="a"), path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"ts": "2026-11-29T10:0')  # a writer that died mid-line
    ledger.append(_record(call_id="b"), path)
    records, broken = ledger.read(path)
    assert [record.call_id for record in records] == ["a", "b"]
    assert broken == 1


def test_spent_on_sums_only_that_day(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    ledger.append(_record(day="2026-11-28", cost=5.0), path)
    ledger.append(_record(day="2026-11-29", cost=0.25), path)
    ledger.append(_record(day="2026-11-29", cost=0.5), path)
    assert ledger.spent_on("2026-11-29", path) == pytest.approx(0.75)
    assert ledger.spent_on("2026-11-30", tmp_path / "absent.jsonl") == 0


class _Flaky:
    """Fails with the given errors, then returns "done"."""

    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.calls = 0

    async def __call__(self) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "done"


class Timeout(Exception):
    pass


class Overloaded(Exception):
    pass


class BadRequest(Exception):
    pass


def _classify(error: Exception) -> Failure | None:
    if isinstance(error, Timeout):
        return Failure("timeout", "Timeout")
    if isinstance(error, Overloaded):
        return Failure("overloaded", "Overloaded 529")
    if isinstance(error, BadRequest):
        return Failure("error", "BadRequest 400")
    return None


async def _no_wait(seconds: float) -> None:
    waits.append(seconds)


waits: list[float] = []


async def _run(send: _Flaky, before: list[int], logged: list[tuple[int, str]]) -> str:
    waits.clear()
    done = await with_retries(
        send,
        classify=_classify,
        before_attempt=before.append,
        log_failure=lambda attempt, failure, took: logged.append((attempt, failure.status)),
        sleep=_no_wait,
    )
    assert done.attempt == send.calls
    return done.value


async def test_a_timeout_and_an_overload_are_retried_and_then_succeed() -> None:
    send, before, logged = _Flaky(Timeout(), Overloaded()), [], []
    assert await _run(send, before, logged) == "done"
    assert before == [1, 2, 3]  # the cap check ran before every attempt
    assert logged == [(1, "timeout"), (2, "overloaded")]
    assert len(waits) == 2


async def test_a_bad_request_is_not_retried() -> None:
    send, before, logged = _Flaky(BadRequest()), [], []
    with pytest.raises(ProviderError) as caught:
        await _run(send, before, logged)
    assert caught.value.status == "error"
    assert send.calls == 1
    assert logged == [(1, "error")]


class Dropped(Exception):
    pass


def _with_drops(error: Exception) -> Failure | None:
    if isinstance(error, Dropped):
        return Failure("error", "APIConnectionError", dropped=True)
    return _classify(error)


async def test_a_dropped_connection_is_logged_as_an_error_and_asked_again() -> None:
    # The full run of 5 Dec lost q3016 and q3017 to two such drops on its first attempt.
    send, logged = _Flaky(Dropped()), []
    done = await with_retries(
        send,
        classify=_with_drops,
        before_attempt=lambda attempt: None,
        log_failure=lambda attempt, failure, took: logged.append((attempt, failure.status)),
        sleep=_no_wait,
    )
    assert (done.value, done.attempt) == ("done", 2)
    assert logged == [(1, "error")]


async def test_a_batch_submission_does_not_ask_again_after_a_dropped_connection() -> None:
    send, logged = _Flaky(Dropped()), []
    with pytest.raises(ProviderError):
        await with_retries(
            send,
            classify=no_resend(_with_drops),
            before_attempt=lambda attempt: None,
            log_failure=lambda attempt, failure, took: logged.append((attempt, failure.status)),
            sleep=_no_wait,
        )
    assert send.calls == 1 and logged == [(1, "error")]
    assert no_resend(_with_drops)(Timeout()) == Failure("timeout", "Timeout")  # still retried
    assert no_resend(_with_drops)(ValueError("bug")) is None


async def test_retries_stop_after_three_attempts() -> None:
    send, before, logged = _Flaky(Timeout(), Timeout(), Timeout(), Timeout()), [], []
    with pytest.raises(ProviderError):
        await _run(send, before, logged)
    assert send.calls == 3
    assert [status for _, status in logged] == ["timeout"] * 3


async def test_the_cap_check_stops_the_next_attempt() -> None:
    send = _Flaky(Timeout())

    def cap(attempt: int) -> None:
        if attempt == 2:
            raise SpendCapReached("over the cap")

    with pytest.raises(SpendCapReached):
        await with_retries(
            send,
            classify=_classify,
            before_attempt=cap,
            log_failure=lambda *a: None,
            sleep=_no_wait,
        )
    assert send.calls == 1


async def test_an_unknown_exception_is_logged_and_raised_as_it_is() -> None:
    send, before, logged = _Flaky(KeyError("bug")), [], []
    with pytest.raises(KeyError):
        await _run(send, before, logged)
    assert logged == [(1, "error")]


async def test_a_cancelled_attempt_is_logged_and_the_cancel_goes_on() -> None:
    import asyncio

    async def slow() -> str:
        await asyncio.sleep(10)
        return "never"

    logged: list[tuple[int, str, str]] = []
    task = asyncio.ensure_future(
        with_retries(
            slow,
            classify=_classify,
            before_attempt=lambda attempt: None,
            log_failure=lambda attempt, failure, took: logged.append(
                (attempt, failure.status, failure.detail)
            ),
            sleep=_no_wait,
        )
    )
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert logged == [(1, "error", "Cancelled")]


def test_back_off_follows_retry_after_and_grows_without_it() -> None:
    assert backoff_s(1, Failure("rate_limit", "429", retry_after_s=7)) == 7
    assert backoff_s(1, Failure("rate_limit", "429", retry_after_s=999)) == 30
    first = backoff_s(1, Failure("timeout", "t"))
    third = backoff_s(3, Failure("timeout", "t"))
    assert 1 <= first < 1.5
    assert 4 <= third < 4.5


class RateLimited(Exception):
    pass


def _classify_with_quota(error: Exception) -> Failure | None:
    if isinstance(error, RateLimited):
        return Failure("rate_limit", "ClientError 429")
    return _classify(error)


async def _run_patient(send: _Flaky, patience: object) -> list[float]:
    from vedic.llm.retry import Patience

    waits.clear()
    assert patience is None or isinstance(patience, Patience)
    await with_retries(
        send,
        classify=_classify_with_quota,
        before_attempt=lambda attempt: None,
        log_failure=lambda attempt, failure, took: None,
        sleep=_no_wait,
        patience=patience,
    )
    return list(waits)


async def test_a_bulk_job_waits_out_a_rate_limit_and_a_question_does_not() -> None:
    from vedic.llm.retry import BULK

    five = [RateLimited() for _ in range(5)]
    slept = await _run_patient(_Flaky(*five), BULK)  # the sixth attempt succeeds
    assert len(slept) == 5 and slept[0] >= 5.0 and max(slept) <= 60.0 + 2.5
    with pytest.raises(ProviderError):
        await _run_patient(_Flaky(*[RateLimited() for _ in range(5)]), None)  # only 3 tries
    with pytest.raises(ProviderError):  # patience is for rate limits only: a timeout keeps 3
        await _run_patient(_Flaky(Timeout(), Timeout(), Timeout(), Timeout()), BULK)
