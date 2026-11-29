"""The model gateway. The only package that imports a provider SDK.

Every other module asks for a role and never names a model:

    from vedic.llm import build_gateway
    gateway = build_gateway()
    reply = await gateway.generate("plan", system=..., user=..., schema=...)

Model IDs, prices and role settings live in ``config/models.yaml``.
"""

from __future__ import annotations

from vedic.core.config import app_config, get_settings
from vedic.llm.cache import ResponseCache
from vedic.llm.calllog import CallLog, JsonlCallLog, MemoryCallLog, PostgresCallLog
from vedic.llm.config import ModelsConfig, load_models_config, models_config
from vedic.llm.errors import (
    ConfigError,
    InvalidOutput,
    LLMError,
    MissingKeyError,
    ModelRefusal,
    ProviderError,
    SpendCapReached,
)
from vedic.llm.gateway import Gateway
from vedic.llm.prompts import Prompt, load_prompt
from vedic.llm.types import Generation, Usage


def build_gateway(
    *,
    call_log: CallLog | None = None,
    daily_cap_usd: float | None = None,
    cache: ResponseCache | None = None,
) -> Gateway:
    """The gateway as configured. Calls are logged to Postgres unless another log is given.
    With a cache, replies already paid for are reused (evaluation runs)."""
    if call_log is None:
        from vedic.core.database import get_async_engine

        call_log = PostgresCallLog(get_async_engine())
    cap = daily_cap_usd if daily_cap_usd is not None else app_config().spend.daily_cap_usd
    return Gateway(
        models_config(), call_log=call_log, daily_cap_usd=cap, settings=get_settings(), cache=cache
    )


__all__ = [
    "CallLog",
    "ConfigError",
    "Gateway",
    "Generation",
    "InvalidOutput",
    "JsonlCallLog",
    "LLMError",
    "MemoryCallLog",
    "MissingKeyError",
    "ModelRefusal",
    "ModelsConfig",
    "PostgresCallLog",
    "Prompt",
    "ProviderError",
    "ResponseCache",
    "SpendCapReached",
    "Usage",
    "build_gateway",
    "load_models_config",
    "load_prompt",
    "models_config",
]
