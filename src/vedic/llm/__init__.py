"""The model gateway. The only package allowed to call Claude or Gemini.

Every other module asks it for a role, never for a model:

    from vedic.llm import complete, complete_structured, embed

It adds the model ID from config/models.yaml, the prompt file and its version, a time limit,
retries for timeouts, rate limits and overloads, token and cost logging, and the daily spend cap.
Tests run it in replay mode (see vedic.llm.recording and vedic.llm.testing) and never pay.
"""

from vedic.llm.citations import Citation, Document, Segment
from vedic.llm.errors import (
    BadOutput,
    CallEnded,
    GatewayError,
    ProviderError,
    RecordingMissing,
    Refused,
    SpendCapReached,
    Truncated,
    UnknownRole,
)
from vedic.llm.gateway import (
    Embeddings,
    Reply,
    StreamEvent,
    Structured,
    Usage,
    complete,
    complete_structured,
    embed,
    stream,
)
from vedic.llm.prompts import PromptRef

__all__ = [
    "BadOutput",
    "CallEnded",
    "Citation",
    "Document",
    "Embeddings",
    "GatewayError",
    "PromptRef",
    "ProviderError",
    "RecordingMissing",
    "Refused",
    "Reply",
    "Segment",
    "SpendCapReached",
    "StreamEvent",
    "Structured",
    "Truncated",
    "UnknownRole",
    "Usage",
    "complete",
    "complete_structured",
    "embed",
    "stream",
]
