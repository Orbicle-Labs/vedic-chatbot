"""The gateway end to end, in replay mode or with fake providers. Invented text only."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from vedic.llm import (
    BadOutput,
    GatewayError,
    ProviderError,
    RecordingMissing,
    Refused,
    SpendCapReached,
    Truncated,
    complete,
    complete_structured,
    embed,
    ledger,
)
from vedic.llm import claude as claude_module
from vedic.llm import gateway as gateway_module
from vedic.llm import gemini as gemini_module
from vedic.llm.claude import ClaudeResult
from vedic.llm.config import model_book
from vedic.llm.gemini import EmbedResult
from vedic.llm.ledger import CallRecord
from vedic.llm.testing import GatewayEnv, register_reply, register_vectors

PROMPT = ("test", 1)
USER = "An invented question about a lamp and a river."


class Route(BaseModel):
    route: str


def _no_client(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError("replay mode must never build a provider client")


class _FakeClient:
    closed = False

    async def close(self) -> None:
        self.closed = True


def _go_live(monkeypatch: pytest.MonkeyPatch, *results: ClaudeResult | Exception) -> list[int]:
    """Live mode with a fake Claude. Returns a list that counts the sends."""
    queue = list(results)
    sends: list[int] = []

    async def fake_send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        sends.append(1)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _FakeClient())
    monkeypatch.setattr(claude_module, "send", fake_send)
    return sends


def _ok(text: str = "a short answer", stop: str = "end_turn") -> ClaudeResult:
    return ClaudeResult(
        text=text, stop_reason=stop, input_tokens=1000, output_tokens=200, thinking_tokens=50
    )


def _lines(env: GatewayEnv) -> list[CallRecord]:
    return ledger.read(env.ledger)[0]


# ---------------------------------------------------------------- replay


async def test_a_registered_reply_is_replayed_without_a_client(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claude_module, "make_client", _no_client)
    register_reply(gateway_env.recordings, role="understand", prompt=PROMPT, user=USER, text="hi")
    reply = await complete("understand", PROMPT, USER)
    assert reply.text == "hi"
    assert reply.mode == "replay"
    assert reply.model == model_book().claude["haiku"].id
    assert reply.prompt == "test/v1"
    assert not gateway_env.ledger.exists()  # a replayed call cost nothing and logs nothing


async def test_a_missing_recording_is_an_error_and_never_a_paid_call(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claude_module, "make_client", _no_client)
    with pytest.raises(RecordingMissing):
        await complete("understand", PROMPT, USER)


async def test_a_structured_reply_is_parsed_into_its_schema(gateway_env: GatewayEnv) -> None:
    register_reply(
        gateway_env.recordings,
        role="understand",
        prompt=PROMPT,
        user=USER,
        text='{"route": "normal"}',
        schema=Route,
    )
    result = await complete_structured("understand", PROMPT, USER, Route)
    assert result.value == Route(route="normal")
    assert result.reply.text == '{"route": "normal"}'


async def test_a_reply_that_breaks_the_schema_raises_bad_output(gateway_env: GatewayEnv) -> None:
    register_reply(
        gateway_env.recordings, role="understand", prompt=PROMPT, user=USER, text="{}", schema=Route
    )
    with pytest.raises(BadOutput):
        await complete_structured("understand", PROMPT, USER, Route)


@pytest.mark.parametrize(
    ("stop", "error"),
    [("refusal", Refused), ("max_tokens", Truncated), ("tool_use", GatewayError)],
)
async def test_a_reply_that_did_not_end_normally_is_never_returned(
    gateway_env: GatewayEnv, stop: str, error: type[Exception]
) -> None:
    register_reply(
        gateway_env.recordings,
        role="understand",
        prompt=PROMPT,
        user=USER,
        text="x",
        stop_reason=stop,
    )
    with pytest.raises(error):
        await complete("understand", PROMPT, USER)


async def test_a_batch_role_is_refused(gateway_env: GatewayEnv) -> None:
    with pytest.raises(GatewayError, match="batch"):
        await complete("judge", PROMPT, USER)


async def test_embed_replays_one_vector_per_text(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gemini_module, "make_client", _no_client)
    texts = ["an invented line", "another invented line"]
    register_vectors(
        gateway_env.recordings, texts=texts, dim=128, vectors=[[0.1] * 128, [0.2] * 128]
    )
    result = await embed(texts, dim=128)
    assert len(result.vectors) == 2
    assert result.mode == "replay"


@pytest.mark.parametrize(
    ("texts", "dim"),
    [([], 768), (["x"] * 101, 768), (["  "], 768), (["x"], 64), (["x"], 4096)],
)
async def test_embed_refuses_bad_input_before_any_call(
    gateway_env: GatewayEnv, texts: list[str], dim: int
) -> None:
    with pytest.raises(GatewayError):
        await embed(texts, dim=dim)


# ---------------------------------------------------------------- live, with fake providers


async def test_a_live_call_writes_one_log_line_with_tokens_cost_and_time(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _go_live(monkeypatch, _ok())
    reply = await complete("understand", PROMPT, USER)
    haiku = model_book().claude["haiku"]
    assert reply.cost_usd == pytest.approx((1000 * haiku.usd_in + 200 * haiku.usd_out) / 1e6)
    [line] = _lines(gateway_env)
    assert line.call_id == reply.call_id
    assert (line.status, line.stop_reason, line.thinking_tokens) == ("ok", "end_turn", 50)
    assert line.cost_usd == reply.cost_usd
    assert line.duration_ms >= 0
    assert line.prompt == "test/v1"
    raw = gateway_env.ledger.read_text(encoding="utf-8")
    assert USER not in raw and "a short answer" not in raw  # numbers and labels only


async def test_a_timeout_is_retried_and_every_attempt_is_logged(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    timeout = anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x.invalid"))
    sends = _go_live(monkeypatch, timeout, _ok())
    reply = await complete("understand", PROMPT, USER)
    assert reply.attempts == 2
    assert len(sends) == 2
    assert [(line.attempt, line.status) for line in _lines(gateway_env)] == [
        (1, "timeout"),
        (2, "ok"),
    ]


async def test_a_dropped_connection_is_asked_again_and_every_attempt_is_logged(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    # q3016 and q3017 of the full run of 5 Dec: `select` failed on its first attempt with no
    # reply at all, and the question was lost.
    dropped = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x.invalid"))
    sends = _go_live(monkeypatch, dropped, _ok())
    reply = await complete("understand", PROMPT, USER)
    assert reply.attempts == 2
    assert len(sends) == 2
    assert [(line.attempt, line.status, line.error) for line in _lines(gateway_env)] == [
        (1, "error", "APIConnectionError"),
        (2, "ok", None),
    ]


async def test_a_call_cut_by_the_callers_time_limit_is_logged_with_an_unknown_cost(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    async def slow_send(client: Any, request: dict[str, Any]) -> ClaudeResult:
        await asyncio.sleep(10)
        return _ok()

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _FakeClient())
    monkeypatch.setattr(claude_module, "send", slow_send)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(complete("understand", PROMPT, USER), timeout=0.05)
    [line] = _lines(gateway_env)
    assert (line.status, line.error, line.cost_complete) == ("error", "Cancelled", False)


async def test_a_bad_request_is_logged_and_not_retried(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = httpx2.Response(400, request=httpx2.Request("POST", "https://x.invalid"))
    bad = anthropic.BadRequestError("invented", response=response, body=None)
    sends = _go_live(monkeypatch, bad, _ok())
    with pytest.raises(ProviderError):
        await complete("understand", PROMPT, USER)
    assert len(sends) == 1
    assert [line.status for line in _lines(gateway_env)] == ["error"]


async def test_a_refusal_is_logged_with_its_cost_and_not_retried(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    sends = _go_live(monkeypatch, _ok(stop="refusal"), _ok())
    with pytest.raises(Refused) as caught:
        await complete("understand", PROMPT, USER)
    assert len(sends) == 1
    [line] = _lines(gateway_env)
    assert line.status == "refused"
    assert line.cost_usd > 0
    # the caller's record can count the paid call, as the call log does
    assert (caught.value.call_id, caught.value.cost_usd) == (line.call_id, line.cost_usd)


async def test_a_cut_off_reply_carries_its_call_id_and_cost(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _go_live(monkeypatch, _ok(stop="max_tokens"))
    with pytest.raises(Truncated) as caught:
        await complete("understand", PROMPT, USER)
    [line] = _lines(gateway_env)
    assert line.status == "truncated"
    assert (caught.value.call_id, caught.value.cost_usd) == (line.call_id, line.cost_usd)
    assert caught.value.cost_usd > 0


def _thought_out(text: str = "", thinking: int = 1199) -> ClaudeResult:
    """A reply that ran to its limit in thought (r115 of 4 Dec, invented numbers)."""
    return ClaudeResult(
        text=text,
        stop_reason="max_tokens",
        input_tokens=1000,
        output_tokens=1200,
        thinking_tokens=thinking,
    )


async def test_a_no_thinking_reply_that_thought_out_is_asked_once_more(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    sends = _go_live(monkeypatch, _thought_out(), _ok(text="a whole answer"))
    reply = await complete("write_normal", PROMPT, USER)
    assert reply.text == "a whole answer"
    assert len(sends) == 2
    first, second = _lines(gateway_env)
    assert (first.status, first.stop_reason, first.retry_of) == ("truncated", "max_tokens", None)
    assert first.cost_usd > 0  # the first call stays logged and paid
    assert (second.status, second.retry_of) == ("ok", first.call_id)
    assert reply.call_id == second.call_id


async def test_a_reply_that_thinks_out_twice_is_cut_off_and_not_asked_a_third_time(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    sends = _go_live(monkeypatch, _thought_out(), _thought_out(), _ok())
    with pytest.raises(Truncated) as caught:
        await complete("write_normal", PROMPT, USER)
    assert len(sends) == 2
    first, second = _lines(gateway_env)
    assert second.retry_of == first.call_id
    assert caught.value.call_id == second.call_id


@pytest.mark.parametrize(
    ("role", "result"),
    [
        ("understand", _thought_out()),  # a role that may think: its limit is its own
        ("write_normal", _thought_out(text="Half a sentence")),  # text came
        ("write_normal", _thought_out(thinking=0)),  # cut off with no thought reported
    ],
)
async def test_only_a_no_thinking_reply_that_thought_out_with_no_text_is_asked_again(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch, role: str, result: ClaudeResult
) -> None:
    sends = _go_live(monkeypatch, result, _ok())
    with pytest.raises(Truncated):
        await complete(role, PROMPT, USER)
    assert len(sends) == 1
    assert [line.retry_of for line in _lines(gateway_env)] == [None]


async def test_record_mode_does_not_keep_a_reply_that_thought_out(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _go_live(monkeypatch, _thought_out(), _ok(text="the kept answer"))
    monkeypatch.setenv("VEDIC_LLM_MODE", "record")
    assert (await complete("write_normal", PROMPT, USER)).text == "the kept answer"
    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    monkeypatch.setattr(claude_module, "make_client", _no_client)
    assert (await complete("write_normal", PROMPT, USER)).text == "the kept answer"


async def test_the_daily_cap_stops_a_call_before_it_is_sent(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)  # one instant, even across 00:00 UTC
    monkeypatch.setattr(ledger, "now_utc", lambda: now)
    today = now.date().isoformat()
    spent = CallRecord(
        ts=f"{today}T00:00:00.000+00:00",
        day=today,
        call_id="earlier",
        attempt=1,
        provider="anthropic",
        model="m",
        status="ok",
        cost_usd=model_book().daily_cap_usd,
    )
    ledger.append(spent, gateway_env.ledger)
    sends = _go_live(monkeypatch, _ok())
    with pytest.raises(SpendCapReached):
        await complete("understand", PROMPT, USER)
    assert sends == []
    assert _lines(gateway_env)[-1].status == "cap_refused"


async def test_record_mode_saves_a_reply_that_replay_then_returns(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _go_live(monkeypatch, _ok(text="recorded answer"))
    monkeypatch.setenv("VEDIC_LLM_MODE", "record")
    await complete("understand", PROMPT, USER)
    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    monkeypatch.setattr(claude_module, "make_client", _no_client)
    assert (await complete("understand", PROMPT, USER)).text == "recorded answer"


async def test_record_mode_asks_only_a_request_not_yet_recorded(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    # C on f9ce687: a gate recording asked every request again, and the models' own drift moved
    # outcomes no prompt had changed. A recorded request is now replayed: not sent, not paid.
    register_reply(gateway_env.recordings, role="understand", prompt=PROMPT, user=USER, text="kept")
    sends = _go_live(monkeypatch, _ok(text="new answer"))
    monkeypatch.setenv("VEDIC_LLM_MODE", "record")
    assert (await complete("understand", PROMPT, USER)).text == "kept"
    assert sends == [] and _lines(gateway_env) == []
    other = "An invented second question?"
    assert (await complete("understand", PROMPT, other)).text == "new answer"
    assert sends == [1] and len(_lines(gateway_env)) == 1  # the missing one is asked and paid
    monkeypatch.setenv("VEDIC_LLM_MODE", "replay")
    assert (await complete("understand", PROMPT, other)).text == "new answer"  # and saved


async def test_record_mode_replays_a_recorded_embedding(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts = ["An invented line to embed."]
    register_vectors(gateway_env.recordings, texts=texts, dim=128, vectors=[[0.3] * 128])
    monkeypatch.setenv("VEDIC_LLM_MODE", "record")
    monkeypatch.setattr(gemini_module, "make_client", _no_client)
    embedded = await embed(texts, dim=128)
    assert embedded.vectors == [[0.3] * 128] and _lines(gateway_env) == []


async def test_a_live_embed_with_the_wrong_number_of_vectors_is_an_error(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def one_combined_vector(client: Any, model_id: str, texts: Any, dim: int) -> EmbedResult:
        return EmbedResult(vectors=[[0.5] * dim], input_tokens=9)

    class _Client:
        pass

    async def _close(client: Any) -> None:
        return None

    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    _paid_tier(monkeypatch)
    monkeypatch.setattr(gemini_module, "make_client", lambda settings, timeout_s: _Client())
    monkeypatch.setattr(gemini_module, "close", _close)
    monkeypatch.setattr(gemini_module, "send", one_combined_vector)
    with pytest.raises(GatewayError, match="2 vectors"):
        await embed(["an invented line", "another invented line"], dim=128)
    assert [line.status for line in _lines(gateway_env)] == ["error"]


def _paid_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    """As if the lead had set providers.gemini_paid_tier: true."""
    book = model_book().model_copy(update={"gemini_paid_tier": True})
    monkeypatch.setattr(gateway_module, "model_book", lambda: book)


async def test_live_gemini_calls_are_refused_while_the_paid_tier_switch_is_off(
    gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    off = model_book().model_copy(update={"gemini_paid_tier": False})  # as before issue #12
    monkeypatch.setattr(gateway_module, "model_book", lambda: off)
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(gemini_module, "make_client", _no_client)
    with pytest.raises(GatewayError, match="paid tier"):
        await embed(["an invented line"], dim=128)
    assert not gateway_env.ledger.exists()  # refused before any attempt


async def test_a_text_longer_than_the_input_limit_is_refused_before_any_call(
    gateway_env: GatewayEnv,
) -> None:
    too_long = "an invented word " * (model_book().embedding.max_input_tokens // 10)
    with pytest.raises(GatewayError, match="cut it without saying so"):
        await embed([too_long], dim=128)
