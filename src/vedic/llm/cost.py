"""Dollar cost of a call, from token counts and the prices in config/models.yaml.

A cost is `complete` only when every billed token type has a price in config. A long prompt
pays the model's long prices (Haiku above 100,000 tokens). The batch discount applies to every
token type, cache reads and writes too: the pricing page says the cache multipliers "stack
with other pricing modifiers, including the Batch API discount" (read 30 Nov, #121).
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
    discount: float = 0.0,
) -> tuple[float, bool]:
    """Return (dollars, complete). Thinking tokens are part of output_tokens and billed as such.
    `discount` is the batch discount, 0.5 for half price, on every token type."""
    prices = model.prices_for(input_tokens + cache_read_tokens + cache_write_tokens)
    cost = (input_tokens * prices.usd_in + output_tokens * prices.usd_out) * (1 - discount)
    complete = True
    for tokens, price in (
        (cache_read_tokens, prices.usd_cache_read),
        (cache_write_tokens, prices.usd_cache_write),
    ):
        if tokens:
            if price is None:
                complete = False
            else:
                cost += tokens * price * (1 - discount)
    return cost / PER_MILLION, complete


def claude_worst_case(model: ClaudeModel, *, prompt_chars: int, max_tokens: int) -> float:
    """An upper bound for the spend cap check, before the call. One token per character is
    more than any of our scripts uses, every prompt token may be a cache write, and the reply
    is assumed to use all of max_tokens."""
    prices = model.prices_for(prompt_chars)
    per_prompt_token = max(prices.usd_in, prices.usd_cache_write or 0.0)
    return (prompt_chars * per_prompt_token + max_tokens * prices.usd_out) / PER_MILLION


def embedding_cost(model: EmbeddingModel, *, input_tokens: int) -> float:
    return input_tokens * model.usd_in / PER_MILLION


def embedding_worst_case(model: EmbeddingModel, *, chars: int) -> float:
    return chars * model.usd_in / PER_MILLION
