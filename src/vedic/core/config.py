"""Settings and config files.

Secrets come from the env file outside the repo (../vedic-secrets/.env by default).
Everything that is not secret lives in config/*.yaml inside the repo.

Each laptop has one checkout of this repo. vedic-local and vedic-secrets sit beside it.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO_ROOT / "config"


def workspace_dir(root: Path = REPO_ROOT) -> Path:
    """The folder that holds vedic-local and vedic-secrets.

    Normally it is the parent of this checkout. VEDIC_HOME overrides it. A checkout that is
    nested deeper uses the nearest parent that holds vedic-secrets or vedic-local.
    """
    override = os.environ.get("VEDIC_HOME")
    if override:
        return Path(override)
    for parent in root.parents:
        if (parent / "vedic-secrets").is_dir() or (parent / "vedic-local").is_dir():
            return parent
    return root.parent


def env_file_path() -> Path:
    """Where the keys live. Override with VEDIC_ENV_FILE."""
    override = os.environ.get("VEDIC_ENV_FILE")
    if override:
        return Path(override)
    return workspace_dir() / "vedic-secrets" / ".env"


class Settings(BaseSettings):
    """Values read from the env file or the process environment (prefix VEDIC_)."""

    model_config = SettingsConfigDict(env_prefix="VEDIC_", extra="ignore")

    env: str = "local"
    local_dir: Path = Field(default_factory=lambda: workspace_dir() / "vedic-local")

    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

    pg_host: str = "127.0.0.1"
    pg_port: int = 5433
    pg_user: str = "vedic"
    pg_db: str = "vedic"
    pg_password: SecretStr | None = None

    qdrant_url: str = "http://127.0.0.1:6333"

    # The review API's admin tokens (D2.5): "label:token,label:token" in the keys file. The
    # label names a reviewer in the review log; the token is never logged or shown.
    admin_tokens: SecretStr | None = None

    @property
    def data_dir(self) -> Path:
        """The Excel export. Read-only."""
        return self.local_dir / "data"

    @property
    def work_dir(self) -> Path:
        """Derived files: parquet, vectors, keyword indexes, batch results."""
        return self.local_dir / "work"

    @property
    def database_url(self) -> str:
        password = self.pg_password.get_secret_value() if self.pg_password else ""
        return (
            f"postgresql+psycopg://{self.pg_user}:{quote(password, safe='')}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_db}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    path = env_file_path()
    if path.exists():
        return Settings(_env_file=path, _env_file_encoding="utf-8")
    return Settings()


def load_config(name: str) -> dict[str, Any]:
    """Read config/<name>.yaml. Model IDs, prices and pipeline switches live there."""
    path = CONFIG_DIR / f"{name}.yaml"
    with path.open(encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle)
    if not isinstance(loaded, dict):
        raise ValueError(f"{path} must hold a mapping at the top level")
    return loaded
