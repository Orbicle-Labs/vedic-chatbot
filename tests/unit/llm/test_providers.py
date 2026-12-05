"""The two provider modules, with fakes. No test here opens a network connection."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import httpx2
import pytest
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, SecretStr

from vedic.core.config import Settings
from vedic.llm import claude, gemini, ledger, prompts, recording
from vedic.llm.errors import GatewayError

LLM_SOURCE = Path(claude.__file__).resolve().parent
_REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def _settings(**keys: str) -> Settings:
    values = {name: SecretStr(value) for name, value in keys.items()}
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


# ---------------------------------------------------------------- keys


async def test_the_claude_client_uses_the_vedic_key_and_never_the_shell_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "shell-key-that-must-not-be-used")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://wrong.example.invalid")
    client = claude.make_client(_settings(anthropic_api_key="vedic-test-key"), timeout_s=5)
    try:
        assert client.api_key == "vedic-test-key"
        assert str(client.base_url).startswith("https://api.anthropic.com")
        assert client.max_retries == 0
    finally:
        await client.close()


async def test_the_gemini_client_uses_the_vedic_key_and_never_the_shell_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "shell-key-that-must-not-be-used")
    monkeypatch.setenv("GEMINI_API_KEY", "shell-key-that-must-not-be-used")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    client = gemini.make_client(_settings(gemini_api_key="vedic-gemini-test"), timeout_s=5)
    try:
        assert client._api_client.api_key == "vedic-gemini-test"
        assert client._api_client.vertexai is False
    finally:
        await gemini.close(client)


@pytest.mark.parametrize("maker", [claude.make_client, gemini.make_client])
def test_an_empty_key_is_refused_before_any_call(maker: Any) -> None:
    with pytest.raises(GatewayError, match="empty"):
        maker(_settings(), timeout_s=5)


def test_the_gateway_reads_only_vedic_environment_variables() -> None:
    from vedic.llm import batch

    names = {
        prompts.PROMPTS_ENV,
        ledger.LEDGER_ENV,
        recording.MODE_ENV,
        recording.RECORDINGS_ENV,
        batch.JOBS_ENV,
    }
    assert all(name.startswith("VEDIC_") for name in names)
    allowed = {"PROMPTS_ENV", "LEDGER_ENV", "MODE_ENV", "RECORDINGS_ENV", "JOBS_ENV"}
    access = re.compile(r"(?:environ(?:\.get)?|getenv)\s*[\[(]\s*([^,\])]+)")
    for path in LLM_SOURCE.glob("*.py"):
        for argument in access.findall(path.read_text(encoding="utf-8")):
            name = argument.strip()
            assert name in allowed, f"{path.name} reads the environment variable {name}"


# ---------------------------------------------------------------- Claude


class _Out(BaseModel):
    route: str


def test_a_claude_request_carries_effort_and_schema_only_when_asked() -> None:
    plain = claude.build_request(
        model_id="m", max_tokens=10, effort=None, system="s", user="u", schema=None
    )
    assert "output_config" not in plain
    full = claude.build_request(
        model_id="m", max_tokens=10, effort="low", system="s", user="u", schema=_Out
    )
    assert full["output_config"]["effort"] == "low"
    assert full["output_config"]["format"]["type"] == "json_schema"
    # the cache breakpoint sits on the fixed prompt, never on the changing question
    assert full["system"] == [{"type": "text", "text": "s", "cache_control": {"type": "ephemeral"}}]
    assert "cache_control" not in full and "cache_control" not in str(full["messages"])
    assert full["messages"] == [{"role": "user", "content": "u"}]


class _Live:
    def __init__(self, message: Any) -> None:
        self.message = message

    async def __aenter__(self) -> _Live:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def get_final_message(self) -> Any:
        return self.message


class _Messages:
    def __init__(self, message: Any) -> None:
        self.message = message
        self.used: list[str] = []

    async def create(self, **params: Any) -> Any:
        self.used.append(f"create {params['max_tokens']}")
        return self.message

    def stream(self, **params: Any) -> _Live:
        self.used.append(f"stream {params['max_tokens']}")
        return _Live(self.message)


async def test_a_long_reply_streams_and_a_short_one_does_not() -> None:
    from anthropic.types import Message

    message = Message.model_validate(
        {
            "id": "msg_invented",
            "type": "message",
            "role": "assistant",
            "model": "m",
            "content": [{"type": "text", "text": "an invented reply"}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
    )
    messages = _Messages(message)
    client: Any = SimpleNamespace(messages=messages)
    for max_tokens in (claude.LONG_REPLY_TOKENS, claude.LONG_REPLY_TOKENS + 1):
        request = claude.build_request(
            model_id="m", max_tokens=max_tokens, effort=None, system="s", user="u", schema=None
        )
        result = await claude.send(client, request)
        assert result.text == "an invented reply" and result.output_tokens == 5
    long = claude.LONG_REPLY_TOKENS + 1
    assert messages.used == [f"create {claude.LONG_REPLY_TOKENS}", f"stream {long}"]
    assert claude.timeout_for(claude.LONG_REPLY_TOKENS, 60.0) == 60.0
    assert claude.timeout_for(long, 60.0) == claude.LONG_REPLY_TIMEOUT_S


def test_a_shared_text_opens_the_user_turn_and_takes_the_one_cache_mark() -> None:
    request = claude.build_request(
        model_id="m",
        max_tokens=10,
        effort=None,
        system="s",
        user="u",
        schema=None,
        shared="an invented topic list",
    )
    mark = {"type": "ephemeral"}
    assert request["system"] == [{"type": "text", "text": "s"}]  # cached with the shared text
    assert request["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "an invented topic list", "cache_control": mark},
                {"type": "text", "text": "u"},
            ],
        }
    ]
    assert str(request).count("cache_control") == 1
    # without a shared text the request is exactly as before, so recorded keys still match
    plain = claude.build_request(
        model_id="m", max_tokens=10, effort=None, system="s", user="u", schema=None, shared=""
    )
    assert plain == claude.build_request(
        model_id="m", max_tokens=10, effort=None, system="s", user="u", schema=None
    )


def _status_error(cls: type[anthropic.APIStatusError], code: int, **headers: str) -> Exception:
    response = httpx2.Response(code, request=_REQUEST, headers=headers)
    return cls("invented error", response=response, body=None)


@pytest.mark.parametrize(
    ("error", "status", "retry_after"),
    [
        (anthropic.APITimeoutError(request=_REQUEST), "timeout", None),
        (_status_error(anthropic.RateLimitError, 429, **{"retry-after": "7"}), "rate_limit", 7.0),
        (_status_error(anthropic.OverloadedError, 529), "overloaded", None),
        (_status_error(anthropic.BadRequestError, 400), "error", None),
        (_status_error(anthropic.InternalServerError, 500), "error", None),
    ],
)
def test_claude_errors_are_sorted(error: Exception, status: str, retry_after: float | None) -> None:
    failure = claude.classify(error)
    assert failure is not None
    assert failure.status == status
    assert failure.retry_after_s == retry_after


def test_an_error_that_is_not_from_the_sdk_is_left_alone() -> None:
    assert claude.classify(ValueError("bug")) is None


def test_a_dropped_claude_connection_is_an_error_that_is_asked_again() -> None:
    dropped = claude.classify(anthropic.APIConnectionError(request=_REQUEST))
    assert dropped is not None
    assert (dropped.status, dropped.detail, dropped.retryable) == (
        "error",
        "APIConnectionError",
        True,
    )
    timeout = claude.classify(anthropic.APITimeoutError(request=_REQUEST))  # its subclass
    assert timeout is not None and (timeout.status, timeout.dropped) == ("timeout", False)
    bad = claude.classify(_status_error(anthropic.BadRequestError, 400))
    assert bad is not None and not bad.retryable


class _FakeMessages:
    def __init__(self, message: anthropic.types.Message) -> None:
        self.message = message
        self.kwargs: dict[str, Any] = {}

    async def create(self, **kwargs: Any) -> anthropic.types.Message:
        self.kwargs = kwargs
        return self.message


async def test_send_reads_the_text_usage_and_thinking_tokens() -> None:
    message = anthropic.types.Message.model_validate(
        {
            "id": "msg_invented",
            "type": "message",
            "role": "assistant",
            "model": "model-h",
            "content": [
                {"type": "thinking", "thinking": "", "signature": "sig"},
                {"type": "text", "text": "ready"},
            ],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {
                "input_tokens": 12,
                "output_tokens": 30,
                "output_tokens_details": {"thinking_tokens": 20},
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
        }
    )
    fake = _FakeMessages(message)
    request = claude.build_request(
        model_id="model-h", max_tokens=50, effort="low", system="s", user="u", schema=None
    )
    result = await claude.send(SimpleNamespace(messages=fake), request)  # type: ignore[arg-type]
    assert result.text == "ready"
    assert (result.input_tokens, result.output_tokens, result.thinking_tokens) == (12, 30, 20)
    assert result.stop_reason == "end_turn"
    assert fake.kwargs["output_config"] == {"effort": "low"}


# ---------------------------------------------------------------- Gemini


def test_each_text_is_wrapped_in_its_own_content() -> None:
    contents = gemini.build_contents(["first invented text", "second invented text"])
    assert len(contents) == 2
    assert [content.parts[0].text for content in contents if content.parts] == [
        "first invented text",
        "second invented text",
    ]


class _FakeModels:
    def __init__(self, response: genai_types.EmbedContentResponse) -> None:
        self.response = response
        self.kwargs: dict[str, Any] = {}

    async def embed_content(self, **kwargs: Any) -> genai_types.EmbedContentResponse:
        self.kwargs = kwargs
        return self.response


async def test_send_returns_one_vector_per_text_and_the_token_count() -> None:
    response = genai_types.EmbedContentResponse(
        embeddings=[
            genai_types.ContentEmbedding(
                values=[0.1, 0.2], statistics=genai_types.ContentEmbeddingStatistics(token_count=4)
            ),
            genai_types.ContentEmbedding(
                values=[0.3, 0.4], statistics=genai_types.ContentEmbeddingStatistics(token_count=6)
            ),
        ]
    )
    fake = _FakeModels(response)
    client = SimpleNamespace(aio=SimpleNamespace(models=fake))
    result = await gemini.send(client, "model-e", ["a", "b"], 2)  # type: ignore[arg-type]
    assert result.vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert result.input_tokens == 10
    assert fake.kwargs["config"].output_dimensionality == 2
    assert len(fake.kwargs["contents"]) == 2


def _google_error(cls: type[genai_errors.APIError], code: int, status: str) -> Exception:
    return cls(code, {"error": {"code": code, "status": status, "message": "invented"}})


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (_google_error(genai_errors.ClientError, 429, "RESOURCE_EXHAUSTED"), "rate_limit"),
        (_google_error(genai_errors.ServerError, 503, "UNAVAILABLE"), "overloaded"),
        (_google_error(genai_errors.ClientError, 400, "FAILED_PRECONDITION"), "error"),
        (_google_error(genai_errors.ServerError, 500, "INTERNAL"), "error"),
        (httpx.ReadTimeout("invented"), "timeout"),
        (httpx2.ConnectTimeout("invented"), "timeout"),
        (httpx.ConnectError("invented"), "error"),
    ],
)
def test_gemini_errors_are_sorted(error: Exception, status: str) -> None:
    failure = gemini.classify(error)
    assert failure is not None
    assert failure.status == status


def test_only_a_dropped_gemini_connection_is_asked_again() -> None:
    dropped = gemini.classify(httpx.ConnectError("invented"))
    assert dropped is not None and dropped.retryable and dropped.status == "error"
    other = gemini.classify(httpx.InvalidURL("invented"))  # an httpx error, but no transport
    assert other is not None and not other.retryable
    for line_dropped in (httpx.ReadError("invented"), httpx.RemoteProtocolError("invented")):
        sorted_ = gemini.classify(line_dropped)
        assert sorted_ is not None and sorted_.retryable, type(line_dropped).__name__
    # Transport errors of the setup fail the same way every time (C's note on b30b46c).
    for setup in (
        httpx.ProxyError("invented"),
        httpx.UnsupportedProtocol("invented"),
        httpx.LocalProtocolError("invented"),
    ):
        sorted_ = gemini.classify(setup)
        assert sorted_ is not None and not sorted_.retryable, type(setup).__name__
    server = gemini.classify(_google_error(genai_errors.ServerError, 500, "INTERNAL"))
    assert server is not None and not server.retryable


def test_a_google_error_detail_holds_the_code_and_status_but_no_message() -> None:
    failure = gemini.classify(_google_error(genai_errors.ClientError, 400, "FAILED_PRECONDITION"))
    assert failure is not None
    assert failure.detail == "ClientError 400 FAILED_PRECONDITION"
