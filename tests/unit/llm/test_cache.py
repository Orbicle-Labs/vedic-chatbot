"""A cached reply is reused, costs nothing and is logged as cached."""

from __future__ import annotations

from pathlib import Path

from vedic.llm import Gateway, MemoryCallLog, ResponseCache, load_models_config
from vedic.llm.providers.scripted import ScriptedProvider


def _gateway(provider: ScriptedProvider, cache: ResponseCache, log: MemoryCallLog) -> Gateway:
    providers = {"anthropic": provider, "google": provider}
    return Gateway.with_providers(load_models_config(), providers, call_log=log, cache=cache)


async def test_a_second_identical_call_is_served_from_the_cache(tmp_path: Path) -> None:
    provider = ScriptedProvider(replies=['{"keep": [1], "can_answer": true}'])
    log = MemoryCallLog()
    gateway = _gateway(provider, ResponseCache(tmp_path), log)
    first = await gateway.generate("select", system="s", user="u", schema={"type": "object"})
    second = await gateway.generate("select", system="s", user="u", schema={"type": "object"})
    assert first.parsed == second.parsed == {"keep": [1], "can_answer": True}
    assert len(provider.requests) == 1
    assert [call.status for call in log.calls] == ["ok", "cached"]
    assert log.calls[1].cost_usd == 0


async def test_streams_and_embeddings_are_cached_too(tmp_path: Path) -> None:
    provider = ScriptedProvider(replies=["ANSWER\na point [P1.1]\n"])
    log = MemoryCallLog()
    gateway = _gateway(provider, ResponseCache(tmp_path), log)
    first = "".join([p async for p in gateway.stream("write", system="s", user="u")])
    second = "".join([p async for p in gateway.stream("write", system="s", user="u")])
    assert first == second
    one = await gateway.embed(["q"], purpose="query")
    two = await gateway.embed(["q"], purpose="query")
    assert one == two
    assert [c.status for c in log.calls] == ["ok", "cached", "ok", "cached"]


async def test_a_changed_prompt_is_not_a_cache_hit(tmp_path: Path) -> None:
    provider = ScriptedProvider(replies=["one", "two"])
    gateway = _gateway(provider, ResponseCache(tmp_path), MemoryCallLog())
    assert (await gateway.generate("write", system="v1", user="u")).text == "one"
    assert (await gateway.generate("write", system="v2", user="u")).text == "two"
