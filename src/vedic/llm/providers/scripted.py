"""A provider that replies from a script. Used by unit tests and dry runs; it never pays.

    provider = ScriptedProvider(replies=["first reply", '{"keep": [1]}'])

Replies are served in order. A reply may be a callable that receives the request, so a
test can answer according to what was asked. Every request is kept in ``requests``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field

from vedic.llm.types import (
    Embeddings,
    EmbedRequest,
    Generation,
    StopReason,
    TextRequest,
    Usage,
)

Reply = str | Callable[[TextRequest], str]


def _token_estimate(text: str) -> int:
    return max(1, len(text) // 4)


@dataclass
class ScriptedProvider:
    replies: list[Reply] = field(default_factory=list)
    stop_reason: StopReason = "end"
    chunk_chars: int = 8
    name: str = "scripted"
    requests: list[TextRequest | EmbedRequest] = field(default_factory=list)

    def _next(self, request: TextRequest) -> Generation:
        self.requests.append(request)
        if not self.replies:
            raise AssertionError("ScriptedProvider has no reply left")
        reply = self.replies.pop(0)
        text = reply(request) if callable(reply) else reply
        usage = Usage(
            input_tokens=_token_estimate(request.system + request.user),
            output_tokens=_token_estimate(text),
            estimated=True,
        )
        parsed = json.loads(text) if request.schema is not None else None
        return Generation(
            text=text,
            stop_reason=self.stop_reason,
            usage=usage,
            served_model_id=request.model_id,
            parsed=parsed,
        )

    async def generate(self, request: TextRequest) -> Generation:
        return self._next(request)

    async def stream(self, request: TextRequest) -> AsyncIterator[str | Generation]:
        generation = self._next(request)
        for start in range(0, len(generation.text), self.chunk_chars):
            yield generation.text[start : start + self.chunk_chars]
        yield generation

    async def embed(self, request: EmbedRequest) -> Embeddings:
        """Deterministic unit vectors from a hash of each text."""
        self.requests.append(request)
        vectors = [_hash_vector(text, request.dim) for text in request.texts]
        tokens = sum(_token_estimate(text) for text in request.texts)
        return Embeddings(vectors=vectors, usage=Usage(input_tokens=tokens, estimated=True))


def _hash_vector(text: str, dim: int) -> list[float]:
    values: list[float] = []
    counter = 0
    while len(values) < dim:
        digest = hashlib.sha256(f"{counter}\x1f{text}".encode()).digest()
        values.extend((byte - 127.5) / 127.5 for byte in digest)
        counter += 1
    values = values[:dim]
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]


def scripted_replies(replies: Sequence[Reply]) -> ScriptedProvider:
    return ScriptedProvider(replies=list(replies))
