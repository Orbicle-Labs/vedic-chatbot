"""The gateway routes roles to models, logs every call and enforces the daily cap."""

from __future__ import annotations

from typing import Any

import pytest

from vedic.llm import (
    ConfigError,
    Gateway,
    InvalidOutput,
    MemoryCallLog,
    ModelRefusal,
    ModelsConfig,
    SpendCapReached,
)
from vedic.llm.providers.scripted import ScriptedProvider
from vedic.llm.types import CallRecord, Usage

CONFIG: dict[str, Any] = {
    "providers": {
        "alpha": {"api_key_setting": "anthropic_api_key"},
        "beta": {"api_key_setting": "gemini_api_key"},
    },
    "models": {
        "big": {
            "provider": "alpha",
            "id": "alpha-big-1",
            "usd_in": 2.0,
            "usd_out": 10.0,
            "options": {"thinking": {"type": "adaptive"}},
        },
        "small": {"provider": "alpha", "id": "alpha-small-1", "usd_in": 0.1, "usd_out": 0.5},
        "vectors": {
            "provider": "beta",
            "id": "beta-embed-1",
            "usd_in": 0.2,
            "embedding": {
                "dim": 8,
                "max_input_tokens": 100,
                "max_batch": 2,
                "query_format": "query: {text}",
                "document_format": "title: {title} | text: {text}",
            },
        },
    },
    "roles": {
        "write": {"model": "big", "max_tokens": 500, "effort": "medium"},
        "plan": {"model": "small", "max_tokens": 100, "effort": "low", "options": {"x": 1}},
        "embed": {"model": "vectors"},
    },
}


def _gateway(
    text: ScriptedProvider | None = None,
    vectors: ScriptedProvider | None = None,
    log: MemoryCallLog | None = None,
    cap: float = 100.0,
) -> tuple[Gateway, MemoryCallLog]:
    log = log or MemoryCallLog()
    providers = {"alpha": text or ScriptedProvider(), "beta": vectors or ScriptedProvider()}
    config = ModelsConfig.model_validate(CONFIG)
    return Gateway.with_providers(config, providers, call_log=log, daily_cap_usd=cap), log


async def test_a_role_reaches_its_model_with_its_settings() -> None:
    text = ScriptedProvider(replies=["fine"])
    gateway, log = _gateway(text)
    reply = await gateway.generate("plan", system="sys", user="question", prompt="plan/v1")
    assert reply.text == "fine"
    request = text.requests[0]
    assert request.model_id == "alpha-small-1"  # type: ignore[union-attr]
    assert request.max_tokens == 100  # type: ignore[union-attr]
    assert request.effort == "low"  # type: ignore[union-attr]
    assert dict(request.options) == {"x": 1}  # type: ignore[union-attr]
    [call] = log.calls
    assert (call.role, call.model, call.status, call.prompt) == ("plan", "small", "ok", "plan/v1")


async def test_model_options_and_role_options_are_merged() -> None:
    text = ScriptedProvider(replies=["done"])
    gateway, _ = _gateway(text)
    await gateway.generate("write", system="s", user="u")
    assert dict(text.requests[0].options) == {"thinking": {"type": "adaptive"}}  # type: ignore[union-attr]


async def test_every_call_is_priced() -> None:
    gateway, log = _gateway(ScriptedProvider(replies=["x" * 400]))
    await gateway.generate("write", system="s" * 400, user="u" * 400)
    [call] = log.calls
    expected = (call.usage.input_tokens * 2.0 + call.usage.output_tokens * 10.0) / 1_000_000
    assert call.cost_usd == pytest.approx(expected)


async def test_no_call_is_made_once_the_daily_cap_is_reached() -> None:
    text = ScriptedProvider(replies=["never"])
    log = MemoryCallLog()
    await log.record(
        CallRecord("write", "alpha", "big", "alpha-big-1", "ok", Usage(), 5.0, latency_ms=1)
    )
    gateway, _ = _gateway(text, log=log, cap=5.0)
    with pytest.raises(SpendCapReached):
        await gateway.generate("write", system="s", user="u")
    assert text.requests == []


async def test_a_refusal_is_logged_and_raised() -> None:
    gateway, log = _gateway(ScriptedProvider(replies=["no"], stop_reason="refusal"))
    with pytest.raises(ModelRefusal):
        await gateway.generate("write", system="s", user="u")
    assert log.calls[0].status == "refusal"


async def test_structured_replies_are_decoded() -> None:
    gateway, _ = _gateway(ScriptedProvider(replies=['{"queries": ["a", "b"]}']))
    reply = await gateway.generate("plan", system="s", user="u", schema={"type": "object"})
    assert reply.parsed == {"queries": ["a", "b"]}


async def test_a_structured_reply_cut_off_is_an_error() -> None:
    gateway, _ = _gateway(ScriptedProvider(replies=["{}"], stop_reason="max_tokens"))
    with pytest.raises(InvalidOutput):
        await gateway.generate("plan", system="s", user="u", schema={"type": "object"})


async def test_a_stream_yields_pieces_and_logs_once_at_the_end() -> None:
    gateway, log = _gateway(ScriptedProvider(replies=["ANSWER\npoint one [P1.1]\n"]))
    pieces = [piece async for piece in gateway.stream("write", system="s", user="u")]
    assert "".join(pieces) == "ANSWER\npoint one [P1.1]\n"
    assert len(pieces) > 1
    assert [call.status for call in log.calls] == ["ok"]


async def test_a_stream_closed_early_is_logged_as_cancelled() -> None:
    gateway, log = _gateway(ScriptedProvider(replies=["a long reply " * 10]))
    stream = gateway.stream("write", system="s", user="u")
    async for _ in stream:
        break
    await stream.aclose()  # type: ignore[attr-defined]
    assert [call.status for call in log.calls] == ["cancelled"]


async def test_embeddings_use_the_purpose_format_and_batch_size() -> None:
    vectors = ScriptedProvider()
    gateway, log = _gateway(vectors=vectors)
    out = await gateway.embed(["one", "two", "three"], purpose="document", titles=["a", "b", "c"])
    assert len(out) == 3 and all(len(vector) == 8 for vector in out)
    batches = [list(request.texts) for request in vectors.requests]  # type: ignore[union-attr]
    assert batches == [
        ["title: a | text: one", "title: b | text: two"],
        ["title: c | text: three"],
    ]
    assert [call.items for call in log.calls] == [2, 1]
    query = await gateway.embed(["q"], purpose="query")
    assert vectors.requests[-1].texts == ["query: q"]  # type: ignore[union-attr]
    assert len(query[0]) == 8


async def test_a_text_role_cannot_be_used_to_embed_and_back() -> None:
    gateway, _ = _gateway()
    with pytest.raises(ConfigError):
        await gateway.embed(["x"], purpose="query", role="write")
    with pytest.raises(ConfigError):
        await gateway.generate("embed", system="s", user="u")


def test_config_rejects_unknown_models_and_missing_limits() -> None:
    broken = {**CONFIG, "roles": {"write": {"model": "nowhere", "max_tokens": 10}}}
    with pytest.raises(ValueError):
        ModelsConfig.model_validate(broken)
    no_limit = {**CONFIG, "roles": {"write": {"model": "big"}}}
    with pytest.raises(ValueError):
        ModelsConfig.model_validate(no_limit)


def test_the_repo_models_config_is_valid_and_uses_no_opus() -> None:
    from vedic.llm import load_models_config

    config = load_models_config()
    assert {"plan", "select", "write", "verify", "judge", "embed"} <= set(config.roles)
    assert not any("opus" in model.id for model in config.models.values())
    assert config.models[config.roles["embed"].model].is_embedding
