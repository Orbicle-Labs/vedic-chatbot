"""Provider adapters, built by name from ``config/models.yaml``.

To add a provider (for example OpenAI): write ``providers/openai.py`` with a class that
satisfies `TextProvider` and/or `EmbedProvider`, add a builder below, add its key to
`vedic.core.config.Settings`, and add it under ``providers`` in ``config/models.yaml``.
"""

from __future__ import annotations

from collections.abc import Callable

from vedic.core.config import Settings
from vedic.llm.config import ProviderSpec
from vedic.llm.errors import ConfigError, MissingKeyError
from vedic.llm.providers.base import EmbedProvider, TextProvider

Provider = TextProvider | EmbedProvider


def _anthropic(api_key: str, spec: ProviderSpec) -> Provider:
    from vedic.llm.providers.anthropic import AnthropicProvider

    return AnthropicProvider(
        api_key=api_key, timeout_s=spec.timeout_s, max_retries=spec.max_retries
    )


def _google(api_key: str, spec: ProviderSpec) -> Provider:
    from vedic.llm.providers.google import GoogleProvider

    return GoogleProvider(api_key=api_key, timeout_s=spec.timeout_s, max_retries=spec.max_retries)


BUILDERS: dict[str, Callable[[str, ProviderSpec], Provider]] = {
    "anthropic": _anthropic,
    "google": _google,
}


def build_provider(name: str, spec: ProviderSpec, settings: Settings) -> Provider:
    if name not in BUILDERS:
        raise ConfigError(f"no adapter for provider {name!r}; known: {sorted(BUILDERS)}")
    api_key = settings.secret(spec.api_key_setting)
    if not api_key:
        setting = f"VEDIC_{spec.api_key_setting.upper()}"
        raise MissingKeyError(f"{setting} is not set (provider {name!r})")
    return BUILDERS[name](api_key, spec)


__all__ = ["BUILDERS", "EmbedProvider", "Provider", "TextProvider", "build_provider"]
