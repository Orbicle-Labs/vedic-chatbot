"""The HTTP service.

    uv run poe api      start it on http://127.0.0.1:8000

The service is stateless: everything it needs lives in Postgres and in read-only index
files, so it scales by running more workers behind the proxy.

Endpoints (see docs/ARCHITECTURE.md for the event stream):
    GET  /healthz              the process is up
    GET  /readyz               the database answers
    POST /v1/ask               the answer pipeline, as server-sent events (milestone M2)
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from vedic import __version__
from vedic.core.database import get_async_engine

app = FastAPI(title="Vedic chatbot", version=__version__)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/readyz")
async def readyz() -> JSONResponse:
    try:
        async with get_async_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse(status_code=503, content={"status": "database unavailable"})
    return JSONResponse(content={"status": "ready"})


@app.post("/v1/ask")
async def ask() -> JSONResponse:
    return JSONResponse(status_code=501, content={"detail": "The answer pipeline comes in M2."})
