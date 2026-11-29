"""The errors the gateway raises. Callers catch these, never a provider SDK's own classes."""

from __future__ import annotations


class GatewayError(Exception):
    """Something in the gateway or its config is wrong. Not retried."""


class UnknownRole(GatewayError):
    """The role is not in config/models.yaml."""


class SpendCapReached(GatewayError):
    """Today's spend plus this call's worst case would pass the daily cap in config/app.yaml."""


class RecordingMissing(GatewayError):
    """Replay mode found no recording for this request. Replay never falls back to a paid call."""


class ProviderError(GatewayError):
    """The provider failed, after any retries the failure allowed.

    `status` is one of: timeout, rate_limit, overloaded, error.
    """

    def __init__(self, status: str, detail: str) -> None:
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class CallEnded(GatewayError):
    """A call that came back and was paid for, but gave no answer. It carries the call's ID
    and cost, so the caller's own record can count them as the call log does."""

    def __init__(self, message: str, *, call_id: str | None = None, cost_usd: float = 0.0) -> None:
        super().__init__(message)
        self.call_id = call_id
        self.cost_usd = cost_usd


class Refused(CallEnded):
    """The model declined to answer (stop reason `refusal`). Never retried."""


class Truncated(CallEnded):
    """The reply hit max_tokens or the context window. A cut-off reply is never an answer."""


class BadOutput(GatewayError):
    """The reply did not match the schema the caller asked for."""
