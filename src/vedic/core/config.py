"""Settings and config files.

Two kinds of configuration, kept apart on purpose:

- Secrets and machine settings come from the environment (prefix ``VEDIC_``) or from the env
  file outside the repo, ``<workspace>/vedic-secrets/.env``. See `Settings`.
- Everything else lives in ``config/*.yaml`` inside the repo, so it is reviewed like code.
  Each file has a typed model; `app_config()` and `pipeline_config()` return them.

The workspace is the folder that holds ``vedic-local`` (data) and ``vedic-secrets`` (keys).
By default it is the parent of this checkout. ``VEDIC_HOME`` overrides it.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO_ROOT / "config"
PROMPTS_DIR = REPO_ROOT / "prompts"


def workspace_dir(root: Path = REPO_ROOT) -> Path:
    """The folder that holds vedic-local and vedic-secrets.

    ``VEDIC_HOME`` wins. Otherwise the nearest parent of the checkout that holds one of the
    two folders, and failing that the checkout's parent.
    """
    override = os.environ.get("VEDIC_HOME")
    if override:
        return Path(override).expanduser()
    for parent in root.parents:
        if (parent / "vedic-secrets").is_dir() or (parent / "vedic-local").is_dir():
            return parent
    return root.parent


def env_file_path() -> Path:
    """Where the keys live. ``VEDIC_ENV_FILE`` overrides it."""
    override = os.environ.get("VEDIC_ENV_FILE")
    if override:
        return Path(override).expanduser()
    return workspace_dir() / "vedic-secrets" / ".env"


class Settings(BaseSettings):
    """Secrets and machine settings. Never logged: secret fields print as ``**********``."""

    model_config = SettingsConfigDict(env_prefix="VEDIC_", extra="ignore")

    env: Literal["local", "server", "test"] = "local"
    log_level: str = "INFO"
    log_json: bool = False
    local_dir: Path = Field(default_factory=lambda: workspace_dir() / "vedic-local")

    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    admin_token: SecretStr | None = None  # the review page

    pg_host: str = "127.0.0.1"
    pg_port: int = 5433
    pg_user: str = "vedic"
    pg_db: str = "vedic"
    pg_password: SecretStr | None = None
    pg_pool_size: int = 10

    @property
    def data_dir(self) -> Path:
        """The Excel export. Read only."""
        return self.local_dir / "data"

    @property
    def work_dir(self) -> Path:
        """Derived files: keyword indexes, batch files, model-call cache, reports."""
        return self.local_dir / "work"

    @property
    def reports_dir(self) -> Path:
        """Evaluation traces and reports. They may quote library text, so they stay here."""
        return self.local_dir / "reports"

    @property
    def database_url(self) -> str:
        password = self.pg_password.get_secret_value() if self.pg_password else ""
        return (
            f"postgresql+psycopg://{self.pg_user}:{quote(password, safe='')}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_db}"
        )

    def secret(self, name: str) -> str | None:
        """The value of a secret field by name, such as ``anthropic_api_key``."""
        value = getattr(self, name, None)
        if value is None:
            return None
        if not isinstance(value, SecretStr):
            raise ValueError(f"{name} is not a secret setting")
        return value.get_secret_value() or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    path = env_file_path()
    if path.exists():
        return Settings(_env_file=path, _env_file_encoding="utf-8")
    return Settings()


def load_yaml(name: str, config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    """Read ``config/<name>.yaml`` as a mapping."""
    path = config_dir / f"{name}.yaml"
    with path.open(encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle)
    if not isinstance(loaded, dict):
        raise ValueError(f"{path} must hold a mapping at the top level")
    return loaded


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------- config/app.yaml


class Scope(_Strict):
    searched_languages: tuple[str, ...]
    excluded_works: tuple[str, ...] = ()


class Spend(_Strict):
    daily_cap_usd: float = Field(gt=0)
    approval_above_usd: float = Field(ge=0)


class Stream(_Strict):
    mode: Literal["points", "tokens"] = "points"


class Links(_Strict):
    mantra_url: str | None = None


class Review(_Strict):
    enabled: bool = True


class Limits(_Strict):
    question_max_chars: int = Field(gt=0)
    turns_remembered: int = Field(ge=0)


class RateLimits(_Strict):
    per_ip_per_minute: int = Field(gt=0)
    per_ip_per_day: int = Field(gt=0)


class Logging(_Strict):
    keep_question_text_days: int = Field(gt=0)
    hash_ip: bool = True


class AppConfig(_Strict):
    scope: Scope
    spend: Spend
    links: Links = Links()
    stream: Stream
    limits: Limits
    rate_limits: RateLimits
    review: Review = Review()
    logging: Logging
    modes: tuple[str, ...]


# ---------------------------------------------------------------- config/pipeline.yaml


class SearchConfig(_Strict):
    rrf_k: int = Field(gt=0)
    vector_top_k: int = Field(gt=0)
    keyword_top_k: int = Field(gt=0)
    candidates: int = Field(gt=0)


class SelectConfig(_Strict):
    enabled: bool
    max_keep: int = Field(gt=0)
    card_snippet_chars: int = Field(gt=0)


class ReadConfig(_Strict):
    mantras_default: int = Field(gt=0)
    mantras_broad: int = Field(gt=0)
    token_budget: int = Field(gt=0)
    role_order: tuple[str, ...]
    wording_roles: tuple[str, ...]


class VerifyConfig(_Strict):
    enabled: bool
    neighbour_sentences: int = Field(ge=0)


class PipelineConfig(_Strict):
    version: int
    search: SearchConfig
    select: SelectConfig
    read: ReadConfig
    verify: VerifyConfig


@lru_cache(maxsize=1)
def app_config() -> AppConfig:
    return AppConfig.model_validate(load_yaml("app"))


@lru_cache(maxsize=1)
def pipeline_config() -> PipelineConfig:
    return PipelineConfig.model_validate(load_yaml("pipeline"))
