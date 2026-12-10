"""Roles, models and prices from config/models.yaml, and the daily caps from config/app.yaml:
one for our own jobs, and one for a visitor's question (`for_a_visitor`), which may be none.

Code asks for a role. Only this module turns a role into a model ID and a price.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from vedic.core.config import load_config
from vedic.llm.errors import GatewayError, UnknownRole


class Prices(BaseModel):
    """US dollars per million tokens. A missing cache price marks a cost as incomplete."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    usd_in: float
    usd_out: float
    usd_cache_write: float | None = None  # 5-minute writes
    usd_cache_read: float | None = None


class ClaudeModel(Prices):
    """One Claude model. Some models price a long prompt higher: `long` above
    `long_prompt_tokens`, counting input, cache reads and cache writes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    id: str
    long_prompt_tokens: int | None = None
    long: Prices | None = None
    thinking_off: dict[str, str] | None = None  # the request's thinking value that turns it off

    def prices_for(self, prompt_tokens: int) -> Prices:
        threshold = self.long_prompt_tokens
        if self.long is not None and threshold is not None and prompt_tokens > threshold:
            return self.long
        return self


class EmbeddingModel(BaseModel):
    """The Gemini embedding model. Prices are US dollars per million input tokens."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    id: str
    usd_in: float
    usd_in_batch: float | None = None
    max_input_tokens: int
    full_dim: int


class Role(BaseModel):
    """What one job uses: a model key, an effort level and an output limit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    no_thinking: bool = False
    max_tokens: int | None = None
    batch: bool = False


class ModelBook(BaseModel):
    """Everything the gateway reads from config, checked once."""

    model_config = ConfigDict(frozen=True)

    claude: dict[str, ClaudeModel]
    embedding: EmbeddingModel
    roles: dict[str, Role]
    daily_cap_usd: float
    # A visitor's question has a cap of its own (`for_a_visitor`). None: no cap.
    visitor_daily_cap_usd: float | None
    gemini_paid_tier: bool = False
    batch_discount: float = 0.0

    def role(self, name: str) -> Role:
        if name not in self.roles:
            raise UnknownRole(f"role {name!r} is not in config/models.yaml")
        role = self.roles[name]
        limit = _RUN_LIMITS.get(name)
        return role if limit is None else role.model_copy(update={"max_tokens": limit})

    def claude_model(self, role: Role) -> ClaudeModel:
        return self.claude[role.model]


def parse_book(models: dict[str, Any], app: dict[str, Any]) -> ModelBook:
    """Build the book from the two parsed YAML files. Fails loudly on anything inconsistent."""
    claude = {
        key: ClaudeModel(key=key, **value)
        for key, value in models["anthropic"].items()
        if isinstance(value, dict)  # batch_discount sits beside the models
    }
    roles = {name: Role(name=name, **value) for name, value in models["roles"].items()}
    for role in roles.values():
        if role.model not in claude:
            raise GatewayError(f"role {role.name!r} names unknown model {role.model!r}")
        if role.no_thinking and claude[role.model].thinking_off is None:
            raise GatewayError(f"role {role.name!r}: model {role.model!r} cannot turn thinking off")
        if role.no_thinking and role.effort in ("xhigh", "max"):
            raise GatewayError(
                f"role {role.name!r}: thinking can be off only at effort high or below"
            )
    paid_tier = app.get("providers", {}).get("gemini_paid_tier", False)
    if not isinstance(paid_tier, bool):
        raise GatewayError("providers.gemini_paid_tier in config/app.yaml must be true or false")
    return ModelBook(
        claude=claude,
        embedding=EmbeddingModel(**models["google"]["embedding"]),
        roles=roles,
        daily_cap_usd=float(app["spend"]["daily_cap_usd"]),
        visitor_daily_cap_usd=_visitor_cap(app["spend"]),
        gemini_paid_tier=paid_tier,
        batch_discount=float(models["anthropic"].get("batch_discount", 0.0)),
    )


def _visitor_cap(spend: Mapping[str, Any]) -> float | None:
    """spend.visitor_daily_cap_usd: null is no cap, a number above 0 is a cap, and a missing
    key is the daily cap itself, the safe side. Anything else is refused."""
    if "visitor_daily_cap_usd" not in spend:
        return float(spend["daily_cap_usd"])
    value = spend["visitor_daily_cap_usd"]
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise GatewayError(
            "spend.visitor_daily_cap_usd in config/app.yaml must be above 0, or null for no cap"
        )
    return float(value)


@lru_cache(maxsize=1)
def model_book() -> ModelBook:
    return parse_book(load_config("models"), load_config("app"))


# Whether the calls of this moment are a visitor's question (POST /v1/ask). Set only by the API,
# around one question, with `for_a_visitor`; every job, test run and command line has the
# default. It follows the question into its tasks and worker threads, as `ledger.tagged` does.
_VISITOR: ContextVar[bool] = ContextVar("vedic_llm_visitor", default=False)


@contextmanager
def for_a_visitor() -> Iterator[None]:
    """The calls inside are a visitor's question: they count under the visitor's cap. Each is
    still written to the call log and held while in flight, as every call is."""
    token = _VISITOR.set(True)
    try:
        yield
    finally:
        _VISITOR.reset(token)


def cap_now(book: ModelBook) -> float | None:
    """The book's cap that a paid call made now counts under: the visitor's cap inside
    `for_a_visitor`, else the daily cap of our own jobs. None: no cap."""
    return book.visitor_daily_cap_usd if _VISITOR.get() else book.daily_cap_usd


# A measuring run's own output limits (#215, #219): role -> max_tokens, in place of the file's,
# for the length of `run_limits`. Only `vedic eval run` sets them; the API, the answer path and
# every other caller read config/models.yaml as it is. A limit changes no model, effort or cap,
# and the gateway's cap check counts it, since every call reads its role through `role()`.
_RUN_LIMITS: dict[str, int] = {}
MAX_RUN_LIMIT = 32_000  # a guard against a typo, far above any role's need


def check_run_limits(limits: Mapping[str, int]) -> dict[str, int | None]:
    """role -> the file's limit, for limits a run may take. Refuses an unknown or batch role
    and a limit outside 1 to MAX_RUN_LIMIT."""
    book = model_book()
    kept: dict[str, int | None] = {}
    for name, tokens in limits.items():
        role = book.roles.get(name)
        if role is None:
            raise UnknownRole(f"role {name!r} is not in config/models.yaml")
        if role.batch:
            raise GatewayError(f"role {name!r} is batch only: a run's limits are for live roles")
        if not 1 <= tokens <= MAX_RUN_LIMIT:
            raise GatewayError(f"a limit for {name!r} must be 1 to {MAX_RUN_LIMIT}, not {tokens}")
        kept[name] = role.max_tokens
    return kept


def extra_output_usd(limits: Mapping[str, int]) -> float:
    """The most one call of each given role can cost above the file's limit, at its model's
    output price: what a run's estimate adds per question (the lead tab, #215)."""
    book = model_book()
    kept = check_run_limits(limits)
    return sum(
        max(0, tokens - (kept[name] or 0)) * book.claude_model(book.roles[name]).usd_out / 1e6
        for name, tokens in limits.items()
    )


@contextmanager
def run_limits(limits: Mapping[str, int]) -> Iterator[dict[str, int | None]]:
    """Give roles other output limits for one measuring run. Yields role -> the file's limit."""
    kept = check_run_limits(limits)
    saved = dict(_RUN_LIMITS)
    _RUN_LIMITS.update(limits)
    try:
        yield kept
    finally:
        _RUN_LIMITS.clear()
        _RUN_LIMITS.update(saved)
