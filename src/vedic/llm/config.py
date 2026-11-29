"""Typed view of ``config/models.yaml``: providers, models with prices, and roles."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vedic.core.config import CONFIG_DIR, load_yaml

Effort = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ProviderSpec(_Strict):
    api_key_setting: str  # a secret field of vedic.core.config.Settings
    timeout_s: float = Field(default=60, gt=0)
    max_retries: int = Field(default=2, ge=0)


class EmbeddingSpec(_Strict):
    dim: int = Field(gt=0)
    max_input_tokens: int = Field(gt=0)
    max_batch: int = Field(gt=0)
    query_format: str = "{text}"
    document_format: str = "{text}"


class ModelSpec(_Strict):
    provider: str
    id: str
    usd_in: float = Field(ge=0)
    usd_out: float = Field(default=0, ge=0)
    usd_cache_read: float | None = Field(default=None, ge=0)
    usd_cache_write: float | None = Field(default=None, ge=0)
    batch_discount: float = Field(default=1.0, gt=0, le=1)
    options: dict[str, Any] = Field(default_factory=dict)
    embedding: EmbeddingSpec | None = None

    @property
    def is_embedding(self) -> bool:
        return self.embedding is not None


class RoleSpec(_Strict):
    model: str
    max_tokens: int | None = Field(default=None, gt=0)
    effort: Effort | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class ModelsConfig(_Strict):
    providers: dict[str, ProviderSpec]
    models: dict[str, ModelSpec]
    roles: dict[str, RoleSpec]

    @model_validator(mode="after")
    def _references_exist(self) -> ModelsConfig:
        for name, model in self.models.items():
            if model.provider not in self.providers:
                raise ValueError(f"model {name!r} names unknown provider {model.provider!r}")
        for name, role in self.roles.items():
            if role.model not in self.models:
                raise ValueError(f"role {name!r} names unknown model {role.model!r}")
            model = self.models[role.model]
            if not model.is_embedding and role.max_tokens is None:
                raise ValueError(f"role {name!r} needs max_tokens")
        return self

    def model_for(self, role: str) -> tuple[RoleSpec, ModelSpec]:
        try:
            spec = self.roles[role]
        except KeyError as error:
            raise KeyError(f"no role {role!r} in config/models.yaml") from error
        return spec, self.models[spec.model]


def load_models_config(config_dir: Path = CONFIG_DIR) -> ModelsConfig:
    return ModelsConfig.model_validate(load_yaml("models", config_dir))


@lru_cache(maxsize=1)
def models_config() -> ModelsConfig:
    return load_models_config()
