"""Gemini through the official ``google-genai`` SDK. Embeddings only for now.

Text generation is added here when a role first points at a Gemini model: implement
``generate`` and ``stream`` with the same shapes as the Anthropic adapter.
"""

from __future__ import annotations

from collections.abc import Sequence

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from vedic.llm.errors import ProviderError
from vedic.llm.types import Embeddings, EmbedRequest, Usage


class GoogleProvider:
    name = "google"

    def __init__(
        self,
        *,
        api_key: str,
        timeout_s: float,
        max_retries: int,
        client: genai.Client | None = None,
    ) -> None:
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=int(timeout_s * 1000),
                retry_options=types.HttpRetryOptions(attempts=max_retries + 1),
            ),
        )

    async def embed(self, request: EmbedRequest) -> Embeddings:
        try:
            response = await self._client.aio.models.embed_content(
                model=request.model_id,
                contents=list(request.texts),
                config=types.EmbedContentConfig(output_dimensionality=request.dim),
            )
        except genai_errors.APIError as error:
            status = int(error.code) if isinstance(error.code, int) else None
            retryable = status is None or status == 429 or status >= 500
            raise ProviderError(
                f"google {status}: {type(error).__name__}", retryable=retryable, status=status
            ) from error

        embeddings = response.embeddings or []
        vectors = [list(item.values or []) for item in embeddings]
        if len(vectors) != len(request.texts) or any(len(v) != request.dim for v in vectors):
            raise ProviderError(
                f"google returned {len(vectors)} vectors for {len(request.texts)} texts",
                retryable=False,
            )
        meta = response.usage_metadata
        if meta is not None and meta.prompt_token_count:
            usage = Usage(input_tokens=meta.prompt_token_count)
        else:
            usage = Usage(input_tokens=estimate_tokens(request.texts), estimated=True)
        return Embeddings(vectors=vectors, usage=usage)


def estimate_tokens(texts: Sequence[str]) -> int:
    """A rough count for when the provider reports none: one token per four UTF-8 bytes."""
    return sum(max(1, len(text.encode("utf-8")) // 4) for text in texts)
