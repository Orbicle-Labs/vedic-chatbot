"""Errors raised by the gateway. Callers catch these, never a provider SDK's own errors."""

from __future__ import annotations


class LLMError(Exception):
    """Base class for every gateway error."""


class ConfigError(LLMError):
    """``config/models.yaml`` names something that does not exist or cannot work."""


class MissingKeyError(LLMError):
    """The key for a provider is not set. The message names the setting, never a value."""


class SpendCapReached(LLMError):
    """Today's spend has reached the daily cap. No paid call is made."""


class ProviderError(LLMError):
    """The provider failed after its own retries."""

    def __init__(self, message: str, *, retryable: bool, status: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class ModelRefusal(LLMError):
    """The model declined to answer. The caller replies with its safe text."""


class InvalidOutput(LLMError):
    """The model's reply did not match the requested shape."""
