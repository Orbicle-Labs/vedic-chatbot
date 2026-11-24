"""One database engine for the whole service.

Every package takes the engine from here, so no session waits on another for a connection.
Session A writes the queries for lib and kb in vedic.db. Session D writes those for ops and qa
in vedic.ops.
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import Engine, create_engine

from vedic.core.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """The engine for the database named in the settings. Nothing connects until first use."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)
