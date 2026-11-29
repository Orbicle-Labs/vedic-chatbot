"""Canned replies for unit tests in any session. They are free, because tests run in replay mode.

    def test_something(tmp_path, monkeypatch):
        env = temp_gateway(tmp_path, monkeypatch.setenv)
        register_reply(env.recordings, role="understand", prompt=("understand", 1),
                       user="an invented question", text='{"route": "normal"}')
        ...  # code under test that calls the gateway with the same role, prompt and user

The reply is found by a hash of the full request, so role, prompt version and user text must
match exactly what the code under test sends. Use invented text only.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from vedic.llm import recording
from vedic.llm.claude import ClaudeResult
from vedic.llm.gateway import claude_call, embedding_request
from vedic.llm.gemini import EmbedResult
from vedic.llm.ledger import LEDGER_ENV
from vedic.llm.prompts import PromptRef


@dataclass(frozen=True)
class GatewayEnv:
    recordings: Path
    ledger: Path


def temp_gateway(tmp_path: Path, setenv: Callable[[str, str], None]) -> GatewayEnv:
    """Replay mode, with recordings and the call log in tmp_path. Pass monkeypatch.setenv."""
    env = GatewayEnv(recordings=tmp_path / "recordings", ledger=tmp_path / "llm_calls.jsonl")
    setenv(recording.RECORDINGS_ENV, str(env.recordings))
    setenv(LEDGER_ENV, str(env.ledger))
    setenv(recording.MODE_ENV, "replay")
    return env


def register_reply(
    directory: Path,
    *,
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    text: str,
    schema: type[BaseModel] | None = None,
    stop_reason: str = "end_turn",
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> str:
    """Save the reply that replay mode returns for this exact call. Returns the recording key."""
    call = claude_call(role, prompt, user, schema)
    result = ClaudeResult(
        text=text,
        stop_reason=stop_reason,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
    recording.save(call.key, result.model_dump(), directory)
    return call.key


def register_vectors(
    directory: Path,
    *,
    texts: Sequence[str],
    dim: int,
    vectors: list[list[float]],
    input_tokens: int | None = None,
) -> str:
    """Save the vectors that replay mode returns for this exact embed call."""
    key = recording.request_key(embedding_request(texts, dim))
    result = EmbedResult(vectors=vectors, input_tokens=input_tokens)
    recording.save(key, result.model_dump(), directory)
    return key
