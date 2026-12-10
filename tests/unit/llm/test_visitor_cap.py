"""The visitor's cap (D-c, the lead's words typed in tab D on 10 Dec 2026): "Remove the daily
money cap for the chatbot: a visitor's question is never refused or limited because of the
day's spend. Keep the cap of 150 dollars for our own bulk jobs." A visitor's question counts
under `spend.visitor_daily_cap_usd`, which is null, and every other call under `daily_cap_usd`.
Fake providers and invented text only: nothing here reaches a provider."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import pytest
import yaml

from vedic.core.config import CONFIG_DIR, load_config
from vedic.llm import SpendCapReached, complete, for_a_visitor, holds, ledger
from vedic.llm import claude as claude_module
from vedic.llm import gateway as gateway_module
from vedic.llm.claude import ClaudeResult
from vedic.llm.config import cap_now, model_book, parse_book
from vedic.llm.errors import GatewayError
from vedic.llm.ledger import CallRecord
from vedic.llm.testing import GatewayEnv

PROMPT = ("test", 1)
USER = "An invented question about a lamp and a river."
NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
TODAY = NOW.date().isoformat()
JOBS_CAP = 40.0


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ledger, "now_utc", lambda: NOW)


class _FakeClient:
    async def close(self) -> None:
        return None


def go_live(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    sends: list[int] = []

    async def send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        sends.append(1)
        return ClaudeResult(
            text="a short answer", stop_reason="end_turn", input_tokens=1000, output_tokens=200
        )

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _FakeClient())
    monkeypatch.setattr(claude_module, "send", send)
    return sends


def caps(monkeypatch: pytest.MonkeyPatch, visitor: float | None) -> None:
    """The jobs' cap at JOBS_CAP and the visitor's as given, read through `model_book()`."""
    book = model_book().model_copy(
        update={
            "daily_cap_usd": JOBS_CAP,
            "visitor_daily_cap_usd": visitor,
            "gemini_paid_tier": True,
        }
    )
    monkeypatch.setattr(gateway_module, "model_book", lambda: book)


def spend(gateway_env: GatewayEnv, usd: float) -> None:
    """The day's spend so far, as one line of the call log."""
    earlier = CallRecord(
        ts=f"{TODAY}T08:00:00.000+00:00",
        day=TODAY,
        call_id="earlier",
        attempt=1,
        provider="anthropic",
        model="m",
        status="ok",
        cost_usd=usd,
    )
    ledger.append(earlier, gateway_env.ledger)


def hold_lines(gateway_env: GatewayEnv) -> list[dict[str, Any]]:
    path = holds.holds_path(TODAY, gateway_env.ledger)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def book_with(spend_block: dict[str, Any]) -> Any:
    return parse_book(load_config("models"), {"spend": spend_block})


# ---------------------------------------------------------------- the setting


def test_the_visitor_cap_is_null_a_number_above_zero_or_missing() -> None:
    assert (
        book_with({"daily_cap_usd": 150, "visitor_daily_cap_usd": None}).visitor_daily_cap_usd
        is None
    )
    assert (
        book_with({"daily_cap_usd": 150, "visitor_daily_cap_usd": 30}).visitor_daily_cap_usd == 30.0
    )
    # A missing key is the jobs' cap: the safe side, never "no cap" by accident.
    assert book_with({"daily_cap_usd": 150}).visitor_daily_cap_usd == 150.0
    for wrong in (0, -1, True, "none", "150"):
        with pytest.raises(GatewayError, match=r"visitor_daily_cap_usd"):
            book_with({"daily_cap_usd": 150, "visitor_daily_cap_usd": wrong})


def test_the_committed_config_keeps_150_for_our_jobs_and_no_cap_for_a_visitor() -> None:
    app = yaml.safe_load((CONFIG_DIR / "app.yaml").read_text(encoding="utf-8"))
    assert app["spend"]["daily_cap_usd"] == 150
    assert app["spend"]["visitor_daily_cap_usd"] is None
    book = model_book()
    assert (book.daily_cap_usd, book.visitor_daily_cap_usd) == (150.0, None)
    assert cap_now(book) == 150.0
    with for_a_visitor():
        assert cap_now(book) is None


async def test_the_visitor_mark_follows_the_question_into_tasks_and_threads_and_ends_with_it() -> (
    None
):
    book = model_book()

    async def in_a_task() -> float | None:
        return cap_now(book)

    with for_a_visitor():
        in_thread = await asyncio.to_thread(cap_now, book)
        in_task = await asyncio.create_task(in_a_task())
    assert (in_thread, in_task) == (None, None)
    assert cap_now(book) == 150.0
    assert await asyncio.to_thread(cap_now, book) == 150.0


# ---------------------------------------------------------------- the gateway


async def test_past_the_jobs_cap_a_visitors_question_is_still_sent_logged_and_held(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    caps(monkeypatch, visitor=None)
    spend(gateway_env, 10 * JOBS_CAP)  # far past the jobs' cap
    sends = go_live(monkeypatch)
    with for_a_visitor():
        reply = await complete("understand", PROMPT, USER)
    assert reply.text == "a short answer" and sends == [1]
    last = ledger.read(gateway_env.ledger)[0][-1]
    assert last.status == "ok" and last.cost_usd > 0  # logged with its cost, as every call
    ops = [line["op"] for line in hold_lines(gateway_env)]
    assert ops == ["hold", "release"]  # held while in flight, as every call
    assert holds.open_holds(TODAY, gateway_env.ledger) == {}


async def test_our_own_jobs_still_stop_at_their_cap_when_the_visitor_has_none(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    caps(monkeypatch, visitor=None)
    spend(gateway_env, JOBS_CAP)
    sends = go_live(monkeypatch)
    with pytest.raises(SpendCapReached, match=r"\$40\.00"):
        await complete("understand", PROMPT, USER)
    assert sends == []
    assert ledger.read(gateway_env.ledger)[0][-1].status == "cap_refused"


async def test_a_visitor_cap_set_to_a_number_stops_the_visitor_and_not_the_jobs(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    caps(monkeypatch, visitor=5.0)
    spend(gateway_env, 5.0)
    sends = go_live(monkeypatch)
    with for_a_visitor(), pytest.raises(SpendCapReached, match=r"\$5\.00"):
        await complete("understand", PROMPT, USER)
    assert sends == []
    await complete("understand", PROMPT, USER)  # a job, under its own 40
    assert sends == [1]
