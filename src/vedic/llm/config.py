"""Roles, models and prices from config/models.yaml, and the daily cap from config/app.yaml.

Code asks for a role. Only this module turns a role into a model ID and a price.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from vedic.core.config import load_config
from vedic.llm.errors import GatewayError, UnknownRole


class ClaudeModel(BaseModel):
    """One Claude model. Prices are US dollars per million tokens."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    key: str
    id: str
    usd_in: float
    usd_out: float
    usd_cache_read: float | None = None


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
    max_tokens: int | None = None
    batch: bool = False


class ModelBook(BaseModel):
    """Everything the gateway reads from config, checked once."""

    model_config = ConfigDict(frozen=True)

    claude: dict[str, ClaudeModel]
    embedding: EmbeddingModel
    roles: dict[str, Role]
    daily_cap_usd: float
    gemini_paid_tier: bool = False

    def role(self, name: str) -> Role:
        if name not in self.roles:
            raise UnknownRole(f"role {name!r} is not in config/models.yaml")
        return self.roles[name]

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
    paid_tier = app.get("providers", {}).get("gemini_paid_tier", False)
    if not isinstance(paid_tier, bool):
        raise GatewayError("providers.gemini_paid_tier in config/app.yaml must be true or false")
    return ModelBook(
        claude=claude,
        embedding=EmbeddingModel(**models["google"]["embedding"]),
        roles=roles,
        daily_cap_usd=float(app["spend"]["daily_cap_usd"]),
        gemini_paid_tier=paid_tier,
    )


@lru_cache(maxsize=1)
def model_book() -> ModelBook:
    return parse_book(load_config("models"), load_config("app"))
