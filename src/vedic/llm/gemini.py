"""Gemini embeddings through the google-genai SDK. Only vedic.llm may import google.genai.

The key comes from settings (VEDIC_GEMINI_API_KEY) and is passed explicitly, with vertexai=False,
so the SDK never falls back to GOOGLE_API_KEY or a Vertex project from the environment.
Without retry options the SDK makes one attempt: retry.py decides.

Two facts from Google's documentation for gemini-embedding-2 (checked 29 Nov 2026):
- A plain list of texts in `contents` comes back as ONE combined vector. Each text is therefore
  wrapped in its own Content, which gives one vector per text.
- The model takes no task_type. The task goes into the text as a prefix, which the caller adds.
"""

from __future__ import annotations

from collections.abc import Sequence

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ConfigDict

from vedic.core.config import Settings
from vedic.llm.errors import GatewayError
from vedic.llm.retry import Failure


class EmbedResult(BaseModel):
    """What one call returned. A recording holds exactly this."""

    model_config = ConfigDict(frozen=True)

    vectors: list[list[float]]
    input_tokens: int | None = None  # None when the response reports no token count


def make_client(settings: Settings, timeout_s: float) -> genai.Client:
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    if not key:
        raise GatewayError("VEDIC_GEMINI_API_KEY is empty. Check with: uv run poe doctor")
    return genai.Client(
        api_key=key,
        vertexai=False,
        http_options=genai_types.HttpOptions(timeout=round(timeout_s * 1000)),  # milliseconds
    )


async def close(client: genai.Client) -> None:
    await client.aio.aclose()
    client.close()


def build_contents(texts: Sequence[str]) -> list[genai_types.Content]:
    """One Content per text, so that each text gets its own vector."""
    return [genai_types.Content(parts=[genai_types.Part.from_text(text=text)]) for text in texts]


def _token_count(response: genai_types.EmbedContentResponse) -> int | None:
    usage = response.usage_metadata
    if usage is not None and usage.prompt_token_count:
        return usage.prompt_token_count
    embeddings = response.embeddings or []
    counts = [
        item.statistics.token_count
        for item in embeddings
        if item.statistics is not None and item.statistics.token_count is not None
    ]
    if embeddings and len(counts) == len(embeddings):
        return round(sum(counts))
    return None


async def send(client: genai.Client, model_id: str, texts: Sequence[str], dim: int) -> EmbedResult:
    response = await client.aio.models.embed_content(
        model=model_id,
        contents=build_contents(texts),
        config=genai_types.EmbedContentConfig(output_dimensionality=dim),
    )
    vectors = [list(item.values or []) for item in response.embeddings or []]
    return EmbedResult(vectors=vectors, input_tokens=_token_count(response))


def _is_timeout(error: Exception) -> bool:
    """httpx and httpx2 both name theirs TimeoutException. Python's own is TimeoutError."""
    return isinstance(error, TimeoutError) or any(
        cls.__name__ == "TimeoutException" for cls in type(error).__mro__
    )


def classify(error: Exception) -> Failure | None:
    """Sort a google-genai error. Rate limit is HTTP 429, overloaded is 503."""
    if _is_timeout(error):
        return Failure("timeout", type(error).__name__)
    if isinstance(error, genai_errors.APIError):
        detail = f"{type(error).__name__} {error.code} {error.status or ''}".strip()
        if error.code == 429:
            return Failure("rate_limit", detail)
        if error.code == 503:
            return Failure("overloaded", detail)
        return Failure("error", detail)
    if type(error).__module__.split(".")[0] in {"httpx", "httpx2"}:
        # A dropped line (connect, read, write, close, or the server ending it) had no reply at
        # all, so it is asked again, as for Claude. A setup error is not: a proxy, a scheme
        # httpx cannot speak, or a request it could not form fails the same way every time
        # (C's note on b30b46c).
        names = {cls.__name__ for cls in type(error).__mro__}
        dropped = bool(names & {"NetworkError", "RemoteProtocolError"})
        return Failure("error", type(error).__name__, dropped=dropped)
    return None
