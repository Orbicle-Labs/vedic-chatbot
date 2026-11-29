"""What an adapter must provide. One adapter per provider SDK.

A provider can generate text, embed text, or both. Adding a provider means writing one
module that satisfies these protocols and registering it in ``vedic.llm.providers``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from vedic.llm.types import Embeddings, EmbedRequest, Generation, TextRequest


@runtime_checkable
class TextProvider(Protocol):
    name: str

    async def generate(self, request: TextRequest) -> Generation:
        """One reply. Raises ProviderError when the provider fails after retries."""
        ...

    def stream(self, request: TextRequest) -> AsyncIterator[str | Generation]:
        """Text pieces as they are written, then one final Generation with the usage."""
        ...


@runtime_checkable
class EmbedProvider(Protocol):
    name: str

    async def embed(self, request: EmbedRequest) -> Embeddings:
        """One vector per text, in order."""
        ...
