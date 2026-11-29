"""Building the pipeline's services from settings and config, once per process."""

from __future__ import annotations

from vedic.core.config import app_config, get_settings, pipeline_config
from vedic.core.database import get_async_engine
from vedic.library.read import PostgresLibrary
from vedic.llm import CallLog, build_gateway, models_config
from vedic.search.indexes import load_indexes
from vedic.search.vectors import PostgresVectorStore

from .approved import PostgresApprovedStore
from .pipeline import Services


def build_services(*, call_log: CallLog | None = None, use_vectors: bool = True) -> Services:
    """The real services: Postgres, the current indexes, the configured gateway.

    ``use_vectors=False`` gives keyword-only search, for a library not yet embedded.
    """
    settings = get_settings()
    app = app_config()
    engine = get_async_engine()
    embed_spec, _ = models_config().model_for("embed")
    return Services(
        gateway=build_gateway(call_log=call_log),
        library=PostgresLibrary(engine),
        indexes=load_indexes(settings.work_dir / "index"),
        pipeline=pipeline_config(),
        app=app,
        vectors=PostgresVectorStore(engine) if use_vectors else None,
        vector_model=embed_spec.model if use_vectors else None,
        approved=PostgresApprovedStore(engine) if use_vectors else None,
        url_pattern=app.links.mantra_url,
    )
