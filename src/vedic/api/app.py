"""The API service.

    uv run poe api      start it on http://127.0.0.1:8000

POST /v1/ask streams the answer as server-sent events (ARCHITECTURE 6.5, vedic.api.stream).
The pipeline is session C's `answer_question`. It is wired in as `app.state.pipeline`, a
function (question, request_id, earlier turns) -> events, so tests can hand in a fake. At start
the app builds the live pipeline for the scope that `VEDIC_API_SCOPE` names, "mini" or "full"
(vedic.api.wiring). Without it, /v1/ask answers 501.

Every request gets a request ID, returned in the header X-Request-ID and in the done and
error events. The session ID comes from the request, or a new one is made, and goes back in
X-Session-ID. An error inside the pipeline becomes a safe error event: the page never sees the
error's text, and the log holds only its class name and the request ID.

The operating mode is read on every request (vedic.guard.modes) and passed to the pipeline.
In `off` every question gets HTTP 503 with a message key, before any model call.

Questions over the rate limits of config/app.yaml get HTTP 429 with a message key and a
Retry-After header, before any model call (vedic.guard.limits). The log holds a salted hash of
the address, never the address.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, Protocol

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from vedic import __version__
from vedic.answer.understand import Turn
from vedic.api import wiring
from vedic.api.sessions import SessionTurns
from vedic.api.stream import client_event, safe_error, sse
from vedic.guard.limits import Limits, RateLimiter
from vedic.guard.modes import Mode, ModeReader
from vedic.ops.audit import record_question

log = structlog.get_logger("vedic.api")

MAX_QUESTION_CHARS = 1000  # ARCHITECTURE 11


class Pipeline(Protocol):
    """(question, request ID, earlier turns of the session, operating mode) -> the events."""

    def __call__(
        self, question: str, request_id: str, earlier: Sequence[Turn] = (), *, mode: Mode = ...
    ) -> AsyncIterator[Any]: ...


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Wire the live pipeline in at start, when VEDIC_API_SCOPE names a scope."""
    scope = os.environ.get(wiring.SCOPE_ENV, "").strip()
    if scope and app.state.pipeline is None:
        app.state.pipeline = await wiring.live_pipeline(wiring.scope_from(scope))
        log.info("pipeline_wired", scope=scope)
    yield


app = FastAPI(title="Vedic chatbot", version=__version__, lifespan=lifespan)
app.state.pipeline = None
app.state.turns = SessionTurns()
app.state.limits = RateLimiter(Limits.from_config())  # config/app.yaml rate_limits
app.state.mode = ModeReader()  # the operating mode, read on every request (vedic.guard.modes)
# (request_id, session_id, earlier turns, record): ops.ask_log, with the file as fallback
app.state.audit = record_question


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

    mode = request.app.state.mode()
    if mode == "off":  # the service is switched off: no question goes on
        return JSONResponse(
            status_code=503,
            content={
                "detail": "The service is paused. Please try later.",
                "message_key": "mode.off",
            },
        )
    request_id = _new_id()
    session_id = body.session_id or _new_id()
    limiter: RateLimiter = request.app.state.limits
    address = request.client.host if request.client is not None else "unknown"
    refusal = limiter.check(address, session_id)
    if refusal is not None:  # costs nothing: the question never reaches the pipeline
        log.info("rate_limited", address=limiter.address_key(address), rule=refusal.message_key)
        return JSONResponse(
            status_code=429,
            content={
                "detail": "Too many questions. Please wait.",
                "message_key": refusal.message_key,
            },
            headers={"Retry-After": str(refusal.retry_after_s)},
        )
    question = body.question
    turns: SessionTurns = request.app.state.turns
    earlier = turns.earlier(session_id)

    async def events() -> AsyncIterator[str]:
        shown: list[str] = []
        try:
            async for event in pipeline(question, request_id, earlier, mode=mode):
                kind = getattr(event, "kind", None)
                if kind in ("done", "error"):
                    record = getattr(event, "record", None)
                    if record is not None:  # every answer writes an audit row (rule 11)
                        request.app.state.audit(request_id, session_id, earlier, record)
                if kind == "sentence" and event.sentence is not None:
                    shown.append(event.sentence.text)
                elif kind == "clarify" and event.clarify is not None:
                    shown.append(event.clarify.question)
                elif kind == "done":  # the turn as the user saw it, for a follow-up
                    answer = event.fixed_text or " ".join(shown)
                    turns.remember(session_id, question, answer)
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
