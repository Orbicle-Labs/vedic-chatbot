"""Database engines. One Postgres holds the library, the indexes and the logs.

Batch jobs (library build, embedding runs) use the synchronous engine. The API uses the
asynchronous one. Both are created once per process and connect on first use.
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from vedic.core.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(settings.database_url, pool_pre_ping=True, pool_size=settings.pg_pool_size)


@lru_cache(maxsize=1)
def get_async_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.database_url, pool_pre_ping=True, pool_size=settings.pg_pool_size
    )
