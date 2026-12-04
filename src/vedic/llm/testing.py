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
from vedic.llm.citations import Document
from vedic.llm.claude import ClaudeResult, RawCitation, RawSegment
from vedic.llm.gateway import claude_call, embedding_request
from vedic.llm.gemini import EmbedResult
from vedic.llm.ledger import JOBS_ENV, LEDGER_ENV
from vedic.llm.prompts import PromptRef


@dataclass(frozen=True)
class GatewayEnv:
    recordings: Path
    ledger: Path


def temp_gateway(tmp_path: Path, setenv: Callable[[str, str], None]) -> GatewayEnv:
    """Replay mode, with recordings, the call log and the batch job files in tmp_path. Pass
    monkeypatch.setenv. The job files too, so a live batch of this laptop's, held against the
    daily cap until it is fetched, never reaches a test's cap check (4 Dec)."""
    env = GatewayEnv(recordings=tmp_path / "recordings", ledger=tmp_path / "llm_calls.jsonl")
    setenv(recording.RECORDINGS_ENV, str(env.recordings))
    setenv(LEDGER_ENV, str(env.ledger))
    setenv(JOBS_ENV, str(tmp_path / "jobs"))
    setenv(recording.MODE_ENV, "replay")
    return env


# A canned piece of a cited reply: its text, and (passage_id, block_start, block_end) for
# each citation, with block_end exclusive as in the API.
CannedSegment = tuple[str, Sequence[tuple[str, int, int]]]


def _raw_segments(
    segments: Sequence[CannedSegment], documents: Sequence[Document]
) -> list[RawSegment]:
    position = {doc.passage_id: index for index, doc in enumerate(documents)}
    raw: list[RawSegment] = []
    for text, cites in segments:
        citations = [
            RawCitation(
                document_index=position[passage_id],
                start_block_index=start,
                end_block_index=end,
                cited_text="".join(documents[position[passage_id]].blocks[start:end]),
            )
            for passage_id, start, end in cites
        ]
        raw.append(RawSegment(text=text, citations=citations))
    return raw


def register_reply(
    directory: Path,
    *,
    role: str,
    prompt: PromptRef | tuple[str, int],
    user: str,
    text: str = "",
    schema: type[BaseModel] | None = None,
    documents: Sequence[Document] = (),
    segments: Sequence[CannedSegment] | None = None,
    stop_reason: str = "end_turn",
    input_tokens: int = 0,
    output_tokens: int = 0,
    for_batch: bool = False,
) -> str:
    """Save the reply that replay mode returns for this exact call, for `complete`, `stream`
    and a batch item alike. Give `text`, or for a cited reply the `documents` and the
    `segments`. Set `for_batch` for a batch role. Returns the recording key."""
    call = claude_call(role, prompt, user, schema, documents, for_batch=for_batch)
    raw = _raw_segments(segments, documents) if segments is not None else []
    if segments is None and text:
        raw = [RawSegment(text=text)]
    result = ClaudeResult(
        text="".join(segment.text for segment in raw) if segments is not None else text,
        stop_reason=stop_reason,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        segments=raw,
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
