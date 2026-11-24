"""The API service.

    uv run poe api      start it on http://127.0.0.1:8000

Only /healthz works today. Session D wires /v1/ask to the answer pipeline in Phase 1 (task D1.2).
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from vedic import __version__

app = FastAPI(title="Vedic chatbot", version=__version__)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/v1/ask")
def ask() -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={"detail": "The answer pipeline is not built yet."},
    )
