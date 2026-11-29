"""Claude through the Anthropic SDK. Only vedic.llm may import anthropic.

The key comes from settings (VEDIC_ANTHROPIC_API_KEY) and is passed explicitly, together with
the base URL. Given a key, the SDK reads no credential from the environment, so a stray
ANTHROPIC_API_KEY in the shell is never used. The SDK's own retries are off: retry.py decides.
"""

from __future__ import annotations

from typing import Any

import anthropic
from pydantic import BaseModel, ConfigDict

from vedic.core.config import Settings
from vedic.llm.errors import GatewayError
from vedic.llm.retry import Failure

BASE_URL = "https://api.anthropic.com"


class ClaudeResult(BaseModel):
    """What one call returned. A recording holds exactly this."""

    model_config = ConfigDict(frozen=True)

    text: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int
    thinking_tokens: int | None = None
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    request_id: str | None = None


def make_client(settings: Settings, timeout_s: float) -> anthropic.AsyncAnthropic:
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
    if not key:
        raise GatewayError("VEDIC_ANTHROPIC_API_KEY is empty. Check with: uv run poe doctor")
    return anthropic.AsyncAnthropic(
        api_key=key, base_url=BASE_URL, max_retries=0, timeout=timeout_s
    )


def build_request(
    *,
    model_id: str,
    max_tokens: int,
    effort: str | None,
    system: str,
    user: str,
    schema: type[BaseModel] | None,
) -> dict[str, Any]:
    """The request as plain data. The recording key is a hash of it."""
    output_config: dict[str, Any] = {}
    if effort is not None:
        output_config["effort"] = effort
    if schema is not None:
        output_config["format"] = {
            "type": "json_schema",
            "schema": anthropic.transform_schema(schema),
        }
    request: dict[str, Any] = {
        "model": model_id,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    if output_config:
        request["output_config"] = output_config
    return request


async def send(client: anthropic.AsyncAnthropic, request: dict[str, Any]) -> ClaudeResult:
    message = await client.messages.create(
        model=request["model"],
        max_tokens=request["max_tokens"],
        system=request["system"],
        messages=request["messages"],
        output_config=request.get("output_config", anthropic.omit),
    )
    usage = message.usage
    details = usage.output_tokens_details
    return ClaudeResult(
        text="".join(block.text for block in message.content if block.type == "text"),
        stop_reason=message.stop_reason,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        thinking_tokens=details.thinking_tokens if details is not None else None,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
        request_id=getattr(message, "_request_id", None),
    )


def _retry_after_s(error: anthropic.APIStatusError) -> float | None:
    value = error.response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def classify(error: Exception) -> Failure | None:
    """Sort an Anthropic SDK error. Overloaded is HTTP 529."""
    if isinstance(error, anthropic.APITimeoutError):  # before APIConnectionError, its parent
        return Failure("timeout", "APITimeoutError")
    if isinstance(error, anthropic.RateLimitError):
        return Failure("rate_limit", "RateLimitError 429", _retry_after_s(error))
    if isinstance(error, anthropic.OverloadedError):
        return Failure("overloaded", f"OverloadedError {error.status_code}")
    if isinstance(error, anthropic.APIStatusError):
        return Failure("error", f"{type(error).__name__} {error.status_code}")
    if isinstance(error, anthropic.APIConnectionError):
        return Failure("error", type(error).__name__)
    return None
