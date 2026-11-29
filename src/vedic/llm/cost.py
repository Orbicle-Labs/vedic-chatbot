"""Dollar cost of a call, from token counts and the prices in config/models.yaml.

A cost is `complete` only when every billed token type has a price in config. Cache writes
have no price yet (task D1.1), so a call that wrote to the cache is logged as incomplete.
"""

from __future__ import annotations

from vedic.llm.config import ClaudeModel, EmbeddingModel

PER_MILLION = 1_000_000


def claude_cost(
    model: ClaudeModel,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> tuple[float, bool]:
    """Return (dollars, complete). Thinking tokens are part of output_tokens and billed as such."""
    cost = input_tokens * model.usd_in + output_tokens * model.usd_out
    complete = True
    if cache_read_tokens:
        if model.usd_cache_read is None:
            complete = False
        else:
            cost += cache_read_tokens * model.usd_cache_read
    if cache_write_tokens:
        complete = False
    return cost / PER_MILLION, complete


def claude_worst_case(model: ClaudeModel, *, prompt_chars: int, max_tokens: int) -> float:
    """An upper bound for the spend cap check, before the call. One token per character is
    more than any of our scripts uses, and the reply is assumed to use all of max_tokens."""
    return (prompt_chars * model.usd_in + max_tokens * model.usd_out) / PER_MILLION


def embedding_cost(model: EmbeddingModel, *, input_tokens: int) -> float:
    return input_tokens * model.usd_in / PER_MILLION


def embedding_worst_case(model: EmbeddingModel, *, chars: int) -> float:
    return chars * model.usd_in / PER_MILLION
