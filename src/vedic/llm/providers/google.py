"""Gemini through the official ``google-genai`` SDK. Embeddings only for now.

Facts from Google's documentation for Gemini Embedding 2 (checked 29 Nov 2026):
- A plain list of texts in ``contents`` comes back as ONE combined vector, so each text is
  sent in its own ``Content`` to get one vector per text.
- The model takes no ``task_type``; the task goes into the text as a prefix (the gateway
  adds it from ``query_format`` and ``document_format`` in config/models.yaml).

The client is built with ``vertexai=False`` and the key passed explicitly, so the SDK never
falls back to ``GOOGLE_API_KEY`` or a Vertex project from the environment.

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
            vertexai=False,
            http_options=types.HttpOptions(
                timeout=int(timeout_s * 1000),
                retry_options=types.HttpRetryOptions(attempts=max_retries + 1),
            ),
        )

    async def embed(self, request: EmbedRequest) -> Embeddings:
        try:
            response = await self._client.aio.models.embed_content(
                model=request.model_id,
                contents=build_contents(request.texts),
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
        reported = token_count(response)
        usage = (
            Usage(input_tokens=reported)
            if reported is not None
            else Usage(input_tokens=estimate_tokens(request.texts), estimated=True)
        )
        return Embeddings(vectors=vectors, usage=usage)


def build_contents(texts: Sequence[str]) -> list[types.Content]:
    """One Content per text, so that each text gets its own vector."""
    return [types.Content(parts=[types.Part.from_text(text=text)]) for text in texts]


def token_count(response: types.EmbedContentResponse) -> int | None:
    """Tokens from the response's usage, or summed from each embedding's statistics."""
    usage = response.usage_metadata
    if usage is not None and usage.prompt_token_count:
        return int(usage.prompt_token_count)
    embeddings = response.embeddings or []
    counts = [
        item.statistics.token_count
        for item in embeddings
        if item.statistics is not None and item.statistics.token_count is not None
    ]
    if embeddings and len(counts) == len(embeddings):
        return round(sum(counts))
    return None


def estimate_tokens(texts: Sequence[str]) -> int:
    """A rough count for when the provider reports none: one token per four UTF-8 bytes."""
    return sum(max(1, len(text.encode("utf-8")) // 4) for text in texts)
