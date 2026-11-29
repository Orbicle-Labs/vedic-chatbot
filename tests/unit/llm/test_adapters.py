"""Adapters translate requests and replies without calling the network."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from vedic.core.config import Settings
from vedic.llm.config import ProviderSpec
from vedic.llm.errors import InvalidOutput, MissingKeyError
from vedic.llm.providers import build_provider
from vedic.llm.providers.anthropic import AnthropicProvider, _params
from vedic.llm.types import TextRequest


def _request(**overrides: Any) -> TextRequest:
    values: dict[str, Any] = {
        "model_id": "model-x",
        "system": "system text",
        "user": "user text",
        "max_tokens": 300,
    }
    values.update(overrides)
    return TextRequest(**values)


def test_effort_schema_and_options_reach_the_anthropic_request() -> None:
    params, betas = _params(
        _request(
            effort="low",
            schema={"type": "object"},
            options={"betas": ["some-beta"], "fallbacks": "default"},
        )
    )
    assert betas == ["some-beta"]
    assert params["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert params["fallbacks"] == "default"
    assert params["messages"] == [{"role": "user", "content": "user text"}]
    assert "temperature" not in params


def test_a_plain_request_has_no_output_config() -> None:
    params, betas = _params(_request())
    assert "output_config" not in params and betas == []


@dataclass
class _FakeMessages:
    reply: Any
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def create(self, **params: Any) -> Any:
        self.calls.append(params)
        return self.reply


def _message(text: str, stop_reason: str = "end_turn") -> Any:
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        model="served-model",
        usage=SimpleNamespace(
            input_tokens=12,
            output_tokens=3,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=4,
        ),
    )


def _provider(reply: Any) -> tuple[AnthropicProvider, _FakeMessages]:
    messages = _FakeMessages(reply)
    client = SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=messages))
    return AnthropicProvider(api_key="unused", timeout_s=1, max_retries=0, client=client), messages  # type: ignore[arg-type]


async def test_only_text_blocks_are_returned_with_usage() -> None:
    provider, _ = _provider(_message("hello"))
    generation = await provider.generate(_request())
    assert generation.text == "hello"
    assert generation.stop_reason == "end"
    assert generation.served_model_id == "served-model"
    assert (generation.usage.input_tokens, generation.usage.cache_write_tokens) == (12, 4)


async def test_beta_options_use_the_beta_endpoint() -> None:
    provider, messages = _provider(_message("ok"))
    await provider.generate(_request(options={"betas": ["b1"]}))
    assert messages.calls[0]["betas"] == ["b1"]


async def test_bad_json_in_a_structured_reply_is_an_error() -> None:
    provider, _ = _provider(_message("not json"))
    with pytest.raises(InvalidOutput):
        await provider.generate(_request(schema={"type": "object"}))


def test_a_missing_key_names_the_setting_and_no_value() -> None:
    with pytest.raises(MissingKeyError, match="VEDIC_ANTHROPIC_API_KEY"):
        build_provider("anthropic", ProviderSpec(api_key_setting="anthropic_api_key"), Settings())


def test_each_text_goes_in_its_own_content_so_each_gets_a_vector() -> None:
    from vedic.llm.providers.google import build_contents

    contents = build_contents(["first", "second"])
    assert len(contents) == 2
    assert [c.parts[0].text for c in contents if c.parts] == ["first", "second"]
