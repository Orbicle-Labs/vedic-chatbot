"""The daily cap under many callers (the lead's audit of 2 Dec, section 5.2): a paid attempt
holds its worst case from before it is sent until its cost is logged, the check and the hold
are one step, and the quick count of the day's spend agrees with a whole read of the call log.
Fake providers and invented text only: nothing here reaches a provider."""

from __future__ import annotations

import asyncio
import json
import random
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from vedic.llm import SpendCapReached, complete, embed, holds, ledger
from vedic.llm import claude as claude_module
from vedic.llm import gateway as gateway_module
from vedic.llm import gemini as gemini_module
from vedic.llm.claude import ClaudeResult
from vedic.llm.config import model_book
from vedic.llm.gemini import EmbedResult
from vedic.llm.ledger import CallRecord
from vedic.llm.testing import GatewayEnv

PROMPT = ("test", 1)
USER = "An invented question about a lamp and a river."
# Every clock of the gateway is `ledger.now_utc`. Each test reads it at one fixed instant, so
# a run across 00:00 UTC cannot split a test over two days (13 failed so in landing 69's
# check, when TODAY was read from the real clock at import).
NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
TODAY = NOW.date().isoformat()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ledger, "now_utc", lambda: NOW)


def record(call_id: str, cost: float, day: str = TODAY, **more: Any) -> CallRecord:
    return CallRecord(
        ts=f"{day}T09:00:00.000+00:00",
        day=day,
        call_id=call_id,
        attempt=1,
        provider="anthropic",
        model="m",
        status="ok",
        cost_usd=cost,
        **more,
    )


def ok() -> ClaudeResult:
    return ClaudeResult(
        text="a short answer", stop_reason="end_turn", input_tokens=1000, output_tokens=200
    )


class _FakeClient:
    async def close(self) -> None:
        return None


def go_live(monkeypatch: pytest.MonkeyPatch, send: Any) -> None:
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _FakeClient())
    monkeypatch.setattr(claude_module, "send", send)


def cap_at(monkeypatch: pytest.MonkeyPatch, usd: float) -> None:
    """The daily cap for one test: only the number is replaced, read through `model_book()`."""
    book = model_book().model_copy(update={"daily_cap_usd": usd, "gemini_paid_tier": True})
    monkeypatch.setattr(gateway_module, "model_book", lambda: book)


def worst_of_one_call() -> float:
    call = gateway_module.claude_call("understand", PROMPT, USER, None)
    return gateway_module._claude_worst(call, USER)


# ---------------------------------------------------------------- the quick count


def test_the_quick_count_agrees_with_a_whole_read_after_every_line(tmp_path: Path) -> None:
    path = tmp_path / "llm_calls.jsonl"
    days = ["2026-11-29", "2026-11-30", "2026-12-01"]
    rng = random.Random(7)
    assert ledger.spent_on(days[0], path) == 0 == ledger.spent_on_scan(days[0], path)

    def same(day: str) -> float:
        """Both counts of the day, equal to a billionth of a dollar: the same lines, added one
        at a time by the quick count and all at once by the whole read."""
        quick, whole = ledger.spent_on(day, path), ledger.spent_on_scan(day, path)
        assert quick == pytest.approx(whole, abs=1e-9)
        return whole

    for n in range(300):
        ledger.append(record(f"c{n}", rng.random() / 7, rng.choice(days)), path)
        if n % 40 == 17:  # a process died in the middle of a line
            with path.open("ab") as handle:
                handle.write(b'{"ts": "2026-11-30T09:00:00", "day": "2026-11-30", "cost_u')
        if n % 9 == 0:
            for day in days:
                same(day)
    assert all(same(day) > 0 for day in days)
    assert ledger.read(path)[1] == 8  # the broken lines, skipped by both counts


def test_the_quick_count_reads_only_what_was_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "llm_calls.jsonl"
    for n in range(50):
        ledger.append(record(f"c{n}", 0.01), path)
    assert ledger.spent_on(TODAY, path) == pytest.approx(0.5)
    parsed: list[int] = []
    real = CallRecord.model_validate_json

    def counting(line: Any, **kwargs: Any) -> CallRecord:
        parsed.append(1)
        return real(line, **kwargs)

    monkeypatch.setattr(CallRecord, "model_validate_json", counting)
    assert ledger.spent_on(TODAY, path) == pytest.approx(0.5)
    assert parsed == []  # nothing new: nothing read again
    ledger.append(record("one-more", 0.25), path)
    assert ledger.spent_on(TODAY, path) == pytest.approx(0.75)
    assert len(parsed) == 1  # the one new line, not the fifty before it


def test_a_log_that_was_replaced_or_cut_is_counted_again_from_its_start(tmp_path: Path) -> None:
    path = tmp_path / "llm_calls.jsonl"
    for n in range(5):
        ledger.append(record(f"c{n}", 1.0), path)
    assert ledger.spent_on(TODAY, path) == 5.0
    path.write_text(record("alone", 0.5).model_dump_json() + "\n", encoding="utf-8")  # shorter
    assert ledger.spent_on(TODAY, path) == 0.5 == ledger.spent_on_scan(TODAY, path)
    other = "".join(record(f"n{n}", 2.0).model_dump_json() + "\n" for n in range(4))
    path.write_text(other, encoding="utf-8")  # another file under the same name, and longer
    assert ledger.spent_on(TODAY, path) == 8.0 == ledger.spent_on_scan(TODAY, path)
    path.unlink()
    assert ledger.spent_on(TODAY, path) == 0


# ---------------------------------------------------------------- holds


def test_two_callers_cannot_both_take_the_last_room(gateway_env: GatewayEnv) -> None:
    ledger.append(record("earlier", 0.40), gateway_env.ledger)
    first = holds.take("a:1", 0.35, cap=1.0)
    second = holds.take("b:1", 0.35, cap=1.0)
    assert isinstance(first, holds.Hold)
    assert second == holds.NoRoom(spent=0.40, held=0.35, batches=0.0, worst=0.35, cap=1.0)
    assert holds.open_holds(TODAY) == {"a:1": 0.35}  # a refusal writes nothing
    holds.release(first)
    assert holds.held_on(TODAY) == 0
    assert isinstance(holds.take("b:1", 0.35, cap=1.0), holds.Hold)  # the room is free again


def test_a_kept_hold_counts_for_the_rest_of_its_day_and_a_new_process_sees_it(
    gateway_env: GatewayEnv,
) -> None:
    hold = holds.take("timed-out:1", 0.30, cap=1.0)
    assert isinstance(hold, holds.Hold)
    holds.keep(hold, "ReadTimeout")
    in_flight = holds.take("died:1", 0.30, cap=1.0)  # its process dies before it settles
    assert isinstance(in_flight, holds.Hold)
    holds._OPEN.clear()  # a new process: nothing in memory, only the file
    ledger._SPENT.clear()
    assert holds.open_holds(TODAY) == {"timed-out:1": 0.30, "died:1": 0.30}
    refused = holds.take("next:1", 0.45, cap=1.0)
    assert isinstance(refused, holds.NoRoom) and refused.held == pytest.approx(0.60)
    lines = holds.holds_path(TODAY).read_text(encoding="utf-8")
    assert '"why": "ReadTimeout"' in lines and "invented" not in lines  # IDs and amounts only


def test_at_the_turn_of_the_utc_day_the_holds_start_again_as_the_cap_does(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [datetime(2026, 12, 1, 23, 59, 50, tzinfo=UTC)]
    monkeypatch.setattr(ledger, "now_utc", lambda: clock[0])
    before_midnight = holds.take("late:1", 0.9, cap=1.0)
    assert isinstance(before_midnight, holds.Hold) and before_midnight.day == "2026-12-01"
    assert isinstance(holds.take("also-late:1", 0.9, cap=1.0), holds.NoRoom)
    clock[0] = datetime(2026, 12, 2, 0, 0, 5, tzinfo=UTC)
    assert holds.held_on("2026-12-02") == 0
    assert isinstance(holds.take("early:1", 0.9, cap=1.0), holds.Hold)  # a new day's room
    holds.release(before_midnight)  # the late call ends after midnight
    assert holds.open_holds("2026-12-01") == {}  # released in the day it was taken on
    assert holds.open_holds("2026-12-02") == {"early:1": 0.9}


def test_the_holds_files_of_days_gone_by_are_removed(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [datetime(2026, 11, 28, 12, 0, tzinfo=UTC)]
    monkeypatch.setattr(ledger, "now_utc", lambda: clock[0])
    for day in (28, 29, 30):
        clock[0] = datetime(2026, 11, day, 12, 0, tzinfo=UTC)
        assert isinstance(holds.take(f"d{day}:1", 0.1, cap=1.0), holds.Hold)
    names = sorted(p.name for p in gateway_env.ledger.parent.glob("llm_holds-*.jsonl"))
    assert names == ["llm_holds-2026-11-29.jsonl", "llm_holds-2026-11-30.jsonl"]


RACER = """
import sys
from datetime import datetime
from vedic.llm import holds, ledger

who, tries, now = sys.argv[1], int(sys.argv[2]), datetime.fromisoformat(sys.argv[3])
ledger.now_utc = lambda: now  # the test's fixed instant, not the real clock
taken = 0
for n in range(tries):
    if isinstance(holds.take(f"{who}-{n}:1", 0.25, cap=1.0), holds.Hold):
        taken += 1
print(taken)
"""


def test_four_processes_racing_for_the_last_room_never_pass_the_cap(
    gateway_env: GatewayEnv, tmp_path: Path
) -> None:
    """The audit's race: every worker read the day's spend, saw room, and went. Here four
    processes each try ten holds of 0.25 against a cap of 1.00 with 0 spent. Exactly four
    fit, whoever gets them."""
    script = tmp_path / "racer.py"
    script.write_text(RACER, encoding="utf-8")
    env = {"VEDIC_LLM_LEDGER": str(gateway_env.ledger)}
    import os

    racers = [
        subprocess.Popen(
            [sys.executable, str(script), f"w{i}", "10", NOW.isoformat()],
            stdout=subprocess.PIPE,
            env={**os.environ, **env},
        )
        for i in range(4)
    ]
    taken = [int(racer.communicate(timeout=120)[0]) for racer in racers]
    assert all(racer.returncode == 0 for racer in racers)
    assert sum(taken) == 4, taken
    assert holds.held_on(TODAY) == 1.0
    lines = holds.holds_path(TODAY).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4 and all(json.loads(line)["op"] == "hold" for line in lines)


# ---------------------------------------------------------------- the gateway


async def test_a_call_in_flight_holds_its_worst_case_until_its_cost_is_logged(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, float] = {}

    async def send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        seen["held"] = holds.held_on(TODAY)
        seen["spent"] = ledger.spent_on(TODAY)
        return ok()

    go_live(monkeypatch, send)
    reply = await complete("understand", PROMPT, USER)
    assert seen == {"held": pytest.approx(worst_of_one_call()), "spent": 0.0}
    assert holds.held_on(TODAY) == 0  # released: the call log holds the real cost now
    assert ledger.spent_on(TODAY) == reply.cost_usd < worst_of_one_call()


async def test_two_calls_racing_for_the_last_room_one_is_never_sent(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Room for one call and a half. Both calls start before either has logged a cent. Before
    2 Dec both read "spent 0", both were sent, and the day ended above its cap."""
    worst = worst_of_one_call()
    cap_at(monkeypatch, 1.5 * worst)
    both_started = asyncio.Event()
    sends: list[int] = []

    async def send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        sends.append(1)
        await asyncio.wait_for(both_started.wait(), timeout=5)
        return ok()

    go_live(monkeypatch, send)

    async def one() -> Any:
        try:
            return await complete("understand", PROMPT, USER)
        finally:
            both_started.set()

    first, second = await asyncio.gather(one(), one(), return_exceptions=True)
    refused = [r for r in (first, second) if isinstance(r, SpendCapReached)]
    assert len(refused) == 1 and len(sends) == 1
    assert "held for calls in flight" in str(refused[0])
    statuses = sorted(line.status for line in ledger.read(gateway_env.ledger)[0])
    assert statuses == ["cap_refused", "ok"]
    assert holds.held_on(TODAY) == 0


async def test_a_timeout_keeps_its_hold_and_a_plain_failure_gives_it_back(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm import ProviderError

    worst = worst_of_one_call()
    timeout = anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x.invalid"))
    queue: list[Any] = [timeout, ok()]

    async def send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[no-any-return]

    go_live(monkeypatch, send)
    reply = await complete("understand", PROMPT, USER)
    assert reply.attempts == 2
    # The attempt that timed out may have been billed: its worst case stays counted today.
    [(key, usd)] = holds.open_holds(TODAY).items()
    assert key.endswith(":1") and usd == pytest.approx(worst)

    response = httpx2.Response(400, request=httpx2.Request("POST", "https://x.invalid"))
    queue.append(anthropic.BadRequestError("invented", response=response, body=None))
    with pytest.raises(ProviderError):
        await complete("understand", PROMPT, USER)
    assert len(holds.open_holds(TODAY)) == 1  # a refused request cost nothing: given back


async def test_a_call_cut_by_the_callers_time_limit_keeps_its_hold(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def slow(client: Any, request: dict[str, Any]) -> ClaudeResult:
        await asyncio.sleep(10)
        return ok()

    go_live(monkeypatch, slow)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(complete("understand", PROMPT, USER), timeout=0.05)
    assert holds.held_on(TODAY) == pytest.approx(worst_of_one_call())
    assert '"why": "Cancelled"' in holds.holds_path(TODAY).read_text(encoding="utf-8")


class _Live:
    async def close(self) -> None:
        return None

    async def get_final_message(self) -> Any:
        raise AssertionError("the stream never reached its end")


def stream_that(monkeypatch: pytest.MonkeyPatch, breaks: Exception | None) -> None:
    """A fake Claude stream that hands over two pieces of text and then goes on for ever, or
    breaks with `breaks`."""

    async def open_stream(client: Any, request: dict[str, Any]) -> _Live:
        return _Live()

    async def pieces(live: _Live) -> Any:
        yield 0, "An invented first sentence. "
        yield 0, "A second one."
        if breaks is not None:
            raise breaks
        await asyncio.sleep(30)

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _FakeClient())
    monkeypatch.setattr(claude_module, "open_stream", open_stream)
    monkeypatch.setattr(claude_module, "stream_pieces", pieces)


def bound_of(written: int) -> float:
    call = gateway_module.claude_call("write_normal", PROMPT, USER, None)
    return gateway_module._claude_bound(call, USER, written)


async def test_a_visitor_who_leaves_mid_answer_costs_what_was_written_not_the_worst_case(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Session D's read of bbfb050: every abandoned answer kept its full worst case until
    midnight UTC, so a hundred of them could fill the cap while little was really spent."""
    from vedic.llm import stream

    stream_that(monkeypatch, breaks=None)
    events = stream("write_normal", PROMPT, USER)
    first = await events.__anext__()
    assert first.kind == "text" and holds.held_on(TODAY) > 0  # in flight: held
    await events.__anext__()
    await events.aclose()  # the visitor is gone

    [line] = ledger.read(gateway_env.ledger)[0]
    written = len("An invented first sentence. A second one.")
    assert (line.status, line.error, line.cost_complete) == ("error", "StreamClosedEarly", False)
    assert line.cost_usd > 0 and line.cost_usd == pytest.approx(bound_of(written))
    call = gateway_module.claude_call("write_normal", PROMPT, USER, None)
    assert line.cost_usd < gateway_module._claude_worst(call, USER)  # not the full worst case
    assert holds.held_on(TODAY) == 0  # given back: the bound is in the call log
    assert ledger.spent_on(TODAY) == pytest.approx(line.cost_usd)


async def test_a_stream_that_breaks_is_counted_the_same_way(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm import stream

    stream_that(monkeypatch, breaks=RuntimeError("an invented failure"))
    with pytest.raises(RuntimeError):
        async for _ in stream("write_normal", PROMPT, USER):
            pass
    [line] = ledger.read(gateway_env.ledger)[0]
    assert (line.status, line.error, line.cost_complete) == ("error", "RuntimeError", False)
    assert line.cost_usd == pytest.approx(
        bound_of(len("An invented first sentence. A second one."))
    )
    assert holds.held_on(TODAY) == 0
    # The bound never passes the worst case, however much was written.
    call = gateway_module.claude_call("write_normal", PROMPT, USER, None)
    assert bound_of(10_000_000) == pytest.approx(gateway_module._claude_worst(call, USER))


def test_an_unfinished_stream_of_a_role_that_thinks_is_counted_at_its_whole_limit(
    gateway_env: GatewayEnv,
) -> None:
    """Session D's read of bc85af9: only streamed text is counted, and thinking is billed and
    never streamed to us. Both streamed roles run without thinking today; a role that thinks
    must not be counted too low, so its bound is its whole output limit."""
    import dataclasses

    call = gateway_module.claude_call("write_normal", PROMPT, USER, None)
    assert call.role.no_thinking  # today's roles: the bound follows what was written
    assert gateway_module._claude_bound(call, USER, 40) < gateway_module._claude_worst(call, USER)
    thinks = dataclasses.replace(call, role=call.role.model_copy(update={"no_thinking": False}))
    assert gateway_module._claude_bound(thinks, USER, 40) == pytest.approx(
        gateway_module._claude_worst(thinks, USER)
    )


def test_a_person_can_list_the_holds_and_give_one_back(gateway_env: GatewayEnv) -> None:
    kept = holds.take("timed-out:1", 0.30, cap=1.0, role="write_deep")
    open_one = holds.take("in-flight:1", 0.20, cap=1.0, role="support_check")
    assert isinstance(kept, holds.Hold) and isinstance(open_one, holds.Hold)
    holds.keep(kept, "ReadTimeout")
    listed = holds.listing(TODAY)
    assert [(i.key, i.usd, i.role, i.state, i.why) for i in listed] == [
        ("timed-out:1", 0.30, "write_deep", "kept", "ReadTimeout"),
        ("in-flight:1", 0.20, "support_check", "open", ""),
    ]
    assert holds.release_by_hand("no-such:1", TODAY, by="reader") is None
    assert holds.release_by_hand("timed-out:1", TODAY, by="reader") == 0.30
    assert [i.key for i in holds.listing(TODAY)] == ["in-flight:1"]
    assert holds.held_on(TODAY) == pytest.approx(0.20)
    assert '"by": "reader"' in holds.holds_path(TODAY).read_text(encoding="utf-8")


def test_a_release_by_hand_leaves_a_line_that_outlives_the_days_holds_file(
    gateway_env: GatewayEnv,
) -> None:
    """Session D's read of bc85af9: the day's holds file is removed after two days, so nothing
    showed afterwards who gave money back to the cap. Each release by hand is also a line in a
    file that is never removed: when, which hold, how much, for which role, and who."""
    import json

    kept = holds.take("timed-out:1", 0.30, cap=1.0, role="write_deep")
    assert isinstance(kept, holds.Hold)
    holds.keep(kept, "ReadTimeout")
    assert holds.releases_by_hand() == []
    assert holds.release_by_hand("no-such:1", TODAY, by="reader") is None
    assert holds.releases_by_hand() == []  # nothing given back, nothing written
    assert holds.release_by_hand("timed-out:1", TODAY, by="reader") == 0.30

    lasting = holds.releases_path()
    assert lasting.parent == gateway_env.ledger.parent
    assert not lasting.name.startswith(holds.PREFIX)  # the sweep of old days never takes it
    [line] = [json.loads(raw) for raw in lasting.read_text(encoding="utf-8").splitlines()]
    assert (line["day"], line["key"], line["usd"], line["role"], line["by"], line["why"]) == (
        TODAY,
        "timed-out:1",
        0.30,
        "write_deep",
        "reader",
        "ReadTimeout",
    )
    assert line["ts"].startswith(TODAY)
    holds.holds_path(TODAY).unlink()  # the day's file is gone, as after two days
    assert [(r["key"], r["by"]) for r in holds.releases_by_hand()] == [("timed-out:1", "reader")]


async def test_a_refused_or_cut_off_reply_is_paid_for_and_its_hold_released(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm import Truncated

    async def cut_off(client: Any, request: dict[str, Any]) -> ClaudeResult:
        return ok().model_copy(update={"stop_reason": "max_tokens"})

    go_live(monkeypatch, cut_off)
    with pytest.raises(Truncated) as caught:
        await complete("understand", PROMPT, USER)
    assert holds.held_on(TODAY) == 0
    assert ledger.spent_on(TODAY) == caught.value.cost_usd > 0


async def test_a_batch_holds_its_worst_case_from_before_it_is_sent_and_a_call_cannot_take_it(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Between a batch's cap check and its job file there was a gap: nothing held the batch's
    worst case while it was being sent, so a call, or a second batch, could take the same room."""
    from types import SimpleNamespace

    from vedic.llm.batch import BatchItem, submit_batch

    monkeypatch.setenv("VEDIC_LLM_JOBS", str(tmp_path / "jobs"))
    items = [BatchItem(key=f"k{n}", user="An invented passage.") for n in range(200)]
    seen: dict[str, Any] = {}

    class Batches:
        async def create(self, requests: Any) -> Any:
            seen["held"] = holds.held_on(TODAY)
            seen["jobs"] = ledger.reserved_usd()
            try:
                await complete("understand", PROMPT, USER)  # a visitor's call, meanwhile
            except SpendCapReached as refused:
                seen["call"] = str(refused)
            return SimpleNamespace(id="msgbatch_invented1")

    class Client:
        messages = SimpleNamespace(batches=Batches())

        async def close(self) -> None:
            return None

    async def send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        raise AssertionError("no room: this call must never be sent")

    go_live(monkeypatch, send)
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: Client())
    probe = gateway_module.claude_call("sets", PROMPT, items[0].user, None, for_batch=True)
    worst = 200 * gateway_module._claude_worst(probe, items[0].user)
    cap_at(monkeypatch, worst + 0.5 * worst_of_one_call())  # the batch fits; one more call not

    job = await submit_batch("sets", PROMPT, items)
    assert job.worst_usd == pytest.approx(worst)
    assert seen["held"] == pytest.approx(worst) and seen["jobs"] == 0  # held before the file
    assert "held for calls in flight" in seen["call"]
    # Sent and saved: the job file holds the worst case now, and the hold is given back.
    assert holds.held_on(TODAY) == 0
    assert ledger.reserved_usd() == pytest.approx(worst)
    assert holds.committed_on(TODAY) == pytest.approx(worst)


def test_the_mode_reader_counts_what_the_cap_counts(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With a large batch held, the gateway refused every paid call while the mode stayed
    normal, because the mode read the call log alone: a visitor got an error, not the limited
    reply. The mode now reads the same count as the cap."""
    from vedic.guard import modes

    jobs = tmp_path / "jobs"
    jobs.mkdir()
    monkeypatch.setenv("VEDIC_LLM_JOBS", str(jobs))
    ledger.append(record("earlier", 0.40), gateway_env.ledger)
    assert isinstance(holds.take("in-flight:1", 0.35, cap=10.0), holds.Hold)
    job = {"job_id": "j1", "mode": "live", "status": "submitted", "worst_usd": 2.0, "keys": []}
    (jobs / "j1.json").write_text(json.dumps(job), encoding="utf-8")
    assert modes._spent_today() == pytest.approx(0.40 + 0.35 + 2.0)
    assert modes.effective_mode("normal", modes._spent_today(), 2.5) == "approved_only"
    assert modes.effective_mode("normal", ledger.spent_on(TODAY), 2.5) == "normal"  # as before
    # The job file is read once, then only when it changes: fetched, it holds nothing.
    (jobs / "j1.json").write_text(json.dumps({**job, "status": "fetched"}), encoding="utf-8")
    assert modes._spent_today() == pytest.approx(0.40 + 0.35)


async def test_a_question_s_total_agrees_with_the_call_log_selector_and_embeddings_included(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every call of one question is tagged with its request ID. The total the runner takes
    for it, the sum of the replies, and what the call log holds under the tag are one number."""

    async def send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        return ok()

    async def vectors(client: Any, model_id: str, texts: Any, dim: int) -> EmbedResult:
        return EmbedResult(vectors=[[0.5] * dim for _ in texts], input_tokens=40)

    async def close(client: Any) -> None:
        return None

    go_live(monkeypatch, send)
    cap_at(monkeypatch, model_book().daily_cap_usd)  # the paid tier on, the cap as it is
    monkeypatch.setattr(gemini_module, "make_client", lambda settings, timeout_s: object())
    monkeypatch.setattr(gemini_module, "close", close)
    monkeypatch.setattr(gemini_module, "send", vectors)

    await complete("understand", PROMPT, USER)  # another question's call, outside the tag
    with ledger.tagged("request-7"):
        understood = await complete("understand", PROMPT, USER)
        embedded = await embed(["an invented line"], dim=128)
        selected, checked = await asyncio.gather(  # tasks started inside carry the tag too
            complete("select", PROMPT, USER), complete("support_check", PROMPT, USER)
        )
    replies = understood.cost_usd + embedded.cost_usd + selected.cost_usd + checked.cost_usd
    logged = ledger.spent_by_tag("request-7", gateway_env.ledger)
    assert logged == pytest.approx(replies) and embedded.cost_usd > 0
    assert ledger.take_spent("request-7") == pytest.approx(logged)
    tagged = [r for r in ledger.read(gateway_env.ledger)[0] if r.tag == "request-7"]
    assert sorted(r.role or r.provider for r in tagged) == [
        "google",
        "select",
        "support_check",
        "understand",
    ]
    assert ledger.spent_on(TODAY) == pytest.approx(logged + understood.cost_usd)
    assert ledger.spent_on(TODAY) == pytest.approx(ledger.spent_on_scan(TODAY), abs=1e-9)
    assert holds.held_on(TODAY) == 0
