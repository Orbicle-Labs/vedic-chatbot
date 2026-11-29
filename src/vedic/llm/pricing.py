"""What a call costs, from its token counts and the prices in config/models.yaml."""

from __future__ import annotations

from vedic.llm.config import ModelSpec
from vedic.llm.types import Usage

_PER_MILLION = 1_000_000


def cost_usd(model: ModelSpec, usage: Usage, *, batch: bool = False) -> float:
    """Cost in US dollars. Cache prices fall back to the input price when not configured."""
    cache_read = model.usd_cache_read if model.usd_cache_read is not None else model.usd_in
    cache_write = model.usd_cache_write if model.usd_cache_write is not None else model.usd_in
    total = (
        usage.input_tokens * model.usd_in
        + usage.output_tokens * model.usd_out
        + usage.cache_read_tokens * cache_read
        + usage.cache_write_tokens * cache_write
    ) / _PER_MILLION
    return total * model.batch_discount if batch else total


def estimate_usd(
    model: ModelSpec, *, input_tokens: int, output_tokens: int = 0, batch: bool = False
) -> float:
    """Estimate for a planned job, before anything is spent."""
    usage = Usage(input_tokens=input_tokens, output_tokens=output_tokens, estimated=True)
    return cost_usd(model, usage, batch=batch)
