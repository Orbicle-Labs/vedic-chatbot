"""The seams between sessions. Each session builds its side and tests against a fake of the other.

Session B provides Embedder, SearchArm, Retriever and Selector.
Session C provides Writer and Verifier, and calls Retriever and Selector.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Protocol

from vedic.contracts.models import (
    Candidate,
    Hit,
    Passage,
    Selection,
    Sentence,
    Understanding,
)


class Embedder(Protocol):
    """Turns text into vectors. The model behind it is set in config, not in code."""

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_queries(self, texts: Sequence[str]) -> list[list[float]]: ...


class SearchArm(Protocol):
    """One way of searching. Arms are switched on and weighted in config/pipeline.yaml."""

    name: str

    async def search(self, understanding: Understanding, k: int) -> list[Hit]: ...


class Retriever(Protocol):
    """Runs the arms, fuses at mantra level and builds the candidate pool."""

    async def retrieve(self, understanding: Understanding) -> list[Candidate]: ...


class Selector(Protocol):
    """Reads the pool and keeps the passages that answer the question."""

    async def select(
        self, understanding: Understanding, candidates: Sequence[Candidate]
    ) -> Selection: ...


class Writer(Protocol):
    """Writes the answer from the selected passages only, sentence by sentence."""

    def write(
        self, understanding: Understanding, passages: Sequence[Passage]
    ) -> AsyncIterator[Sentence]: ...


class Verifier(Protocol):
    """Checks one sentence against the passages it cites and returns it with its checks."""

    async def verify(self, sentence: Sentence, passages: Mapping[str, Passage]) -> Sentence: ...
