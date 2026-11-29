"""Claude through the official Anthropic SDK.

What the adapter does with a request:
- ``effort`` goes to ``output_config.effort``; a schema goes to ``output_config.format``.
- ``options`` from config are passed as they are (for example ``thinking`` or ``fallbacks``).
  ``options.betas`` sends the request through the beta endpoint with those beta headers.
- No ``temperature``, no assistant prefill and no forced tool choice: current models reject them.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import anthropic

from vedic.llm.errors import InvalidOutput, ProviderError
from vedic.llm.types import Generation, StopReason, TextRequest, Usage

_STOP_REASONS: dict[str, StopReason] = {
    "end_turn": "end",
    "stop_sequence": "end",
    "max_tokens": "max_tokens",
    "refusal": "refusal",
}


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        timeout_s: float,
        max_retries: int,
        client: anthropic.AsyncAnthropic | None = None,
    ) -> None:
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout_s, max_retries=max_retries
        )

    async def generate(self, request: TextRequest) -> Generation:
        params, betas = _params(request)
        try:
            if betas:
                message = await self._client.beta.messages.create(betas=betas, **params)
            else:
                message = await self._client.messages.create(**params)
        except anthropic.APIError as error:
            raise _provider_error(error) from error
        return _generation(message, request)

    async def stream(self, request: TextRequest) -> AsyncIterator[str | Generation]:
        params, betas = _params(request)
        try:
            if betas:
                async with self._client.beta.messages.stream(betas=betas, **params) as stream:
                    async for text in stream.text_stream:
                        yield text
                    message: Any = await stream.get_final_message()
            else:
                async with self._client.messages.stream(**params) as stream_:
                    async for text in stream_.text_stream:
                        yield text
                    message = await stream_.get_final_message()
        except anthropic.APIError as error:
            raise _provider_error(error) from error
        yield _generation(message, request)


def _params(request: TextRequest) -> tuple[dict[str, Any], list[str]]:
    options = dict(request.options)
    betas = [str(beta) for beta in options.pop("betas", [])]
    output_config: dict[str, Any] = {}
    if request.effort:
        output_config["effort"] = request.effort
    if request.schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": dict(request.schema)}
    params: dict[str, Any] = {
        "model": request.model_id,
        "max_tokens": request.max_tokens,
        "system": request.system,
        "messages": [{"role": "user", "content": request.user}],
    }
    if output_config:
        params["output_config"] = output_config
    params.update(options)
    return params, betas


def _generation(message: Any, request: TextRequest) -> Generation:
    text = "".join(block.text for block in message.content if block.type == "text")
    usage = message.usage
    stop_reason = _STOP_REASONS.get(str(message.stop_reason), "other")
    parsed = None
    if request.schema is not None and stop_reason == "end":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as error:
            raise InvalidOutput(f"reply is not valid JSON: {error.msg}") from error
    return Generation(
        text=text,
        stop_reason=stop_reason,
        usage=Usage(
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
        ),
        served_model_id=str(message.model),
        provider_request_id=getattr(message, "_request_id", None),
        parsed=parsed,
    )


def _provider_error(error: anthropic.APIError) -> ProviderError:
    """Map SDK errors. The SDK has already retried connection errors, 408, 409, 429 and 5xx."""
    if isinstance(error, anthropic.APIStatusError):
        retryable = error.status_code in (408, 409, 429) or error.status_code >= 500
        return ProviderError(
            f"anthropic {error.status_code}: {type(error).__name__}",
            retryable=retryable,
            status=error.status_code,
        )
    return ProviderError(f"anthropic: {type(error).__name__}", retryable=True)
