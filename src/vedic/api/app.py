"""The API service.

    uv run poe api      start it on http://127.0.0.1:8000

POST /v1/ask streams the answer as server-sent events (ARCHITECTURE 6.5, vedic.api.stream).
The pipeline is session C's `answer_question`. It is wired in as `app.state.pipeline`, a
function (question, request_id) -> events, so tests can hand in a fake. Until it is wired,
/v1/ask answers 501.

Every request gets a request ID, returned in the header X-Request-ID and in the done and
error events. The session ID comes from the request, or a new one is made, and goes back in
X-Session-ID. An error inside the pipeline becomes a safe error event: the page never sees the
error's text, and the log holds only its class name and the request ID.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from vedic import __version__
from vedic.api.stream import client_event, safe_error, sse
from vedic.ops import asklog

log = structlog.get_logger("vedic.api")

MAX_QUESTION_CHARS = 1000  # ARCHITECTURE 11

Pipeline = Callable[[str, str], AsyncIterator[Any]]

app = FastAPI(title="Vedic chatbot", version=__version__)
app.state.pipeline = None


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    session_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


def _new_id() -> str:
    return uuid.uuid4().hex


@app.post("/v1/ask", response_model=None)
async def ask(request: Request, body: AskRequest | None = None) -> JSONResponse | StreamingResponse:
    pipeline: Pipeline | None = request.app.state.pipeline
    if pipeline is None:
        return JSONResponse(
            status_code=501, content={"detail": "The answer pipeline is not wired in yet."}
        )
    if body is None or not body.question.strip():
        return JSONResponse(status_code=422, content={"detail": "A question is needed."})

    request_id = _new_id()
    session_id = body.session_id or _new_id()
    question = body.question

    async def events() -> AsyncIterator[str]:
        try:
            async for event in pipeline(question, request_id):
                if getattr(event, "kind", None) in ("done", "error"):
                    record = getattr(event, "record", None)
                    if record is not None:  # every answer writes an audit row (rule 11)
                        asklog.append(request_id, session_id, record)
                yield sse(client_event(event, request_id))
        except Exception as error:  # the API returns the safe reply and logs the error
            log.error("ask_failed", request_id=request_id, error=type(error).__name__)
            yield sse(safe_error(request_id))

    headers = {
        "X-Request-ID": request_id,
        "X-Session-ID": session_id,
        "Cache-Control": "no-cache",
    }
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)
