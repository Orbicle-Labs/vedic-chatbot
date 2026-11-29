"""The HTTP service.

    uv run poe api      http://127.0.0.1:8000 (the chat page at /)

The service is stateless: shared state lives in Postgres and the indexes are read-only
files, so it scales by running more workers (``uvicorn --workers N``) behind the proxy.

Endpoints:
    GET  /healthz                     the process is up
    GET  /readyz                      the database answers and the pipeline is loaded
    POST /v1/ask                      answer a question, as server-sent events
    GET  /v1/mantras/{mantra_id}      a mantra and all its commentaries (no model call)
    POST /v1/feedback                 a visitor's rating of an answer
    GET  /v1/review/recent            recent answers           (admin token)
    POST /v1/review/approve           approve an answer        (admin token)
    POST /v1/review/mode              set the operating mode   (admin token)
"""

from __future__ import annotations

import hmac
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass, replace
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from vedic import __version__
from vedic.answer import messages
from vedic.answer.cite import reference_for
from vedic.answer.pipeline import AnswerRun, Services
from vedic.answer.steps import Turn
from vedic.contracts import Decision, DoneEvent, StreamEvent
from vedic.core.config import REPO_ROOT, AppConfig, Settings, app_config, get_settings
from vedic.core.database import get_async_engine
from vedic.core.log import configure_logging, get_logger
from vedic.ops import asklog, review
from vedic.ops.guard import ModeCache, over_limit

log = get_logger(__name__)
WEB_DIR = REPO_ROOT / "web"


@dataclass
class State:
    settings: Settings
    config: AppConfig
    engine: AsyncEngine
    mode: ModeCache
    services: Services | None
    load_error: str | None


def _load_services() -> tuple[Services | None, str | None]:
    try:
        from vedic.answer.services import build_services

        return build_services(), None
    except Exception as error:  # the service starts; /readyz and /v1/ask report it
        return None, f"{type(error).__name__}: {error}"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    engine = get_async_engine()
    services, error = _load_services()
    if error:
        log.warning("pipeline_not_loaded", error=error)
    app.state.vedic = State(settings, app_config(), engine, ModeCache(engine), services, error)
    yield
    await engine.dispose()


app = FastAPI(title="Vedic chatbot", version=__version__, lifespan=lifespan)


def state(request: Request) -> State:
    value: State = request.app.state.vedic
    return value


StateDep = Annotated[State, Depends(state)]


# ---------------------------------------------------------------- health


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/readyz")
async def readyz(current: StateDep) -> JSONResponse:
    try:
        async with current.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return JSONResponse(status_code=503, content={"status": "database unavailable"})
    if current.services is None:
        return JSONResponse(status_code=503, content={"status": "pipeline not loaded"})
    return JSONResponse(
        content={"status": "ready", "indexes": current.services.indexes.fingerprint}
    )


# ---------------------------------------------------------------- ask


class TurnIn(BaseModel):
    question: str = Field(max_length=2000)
    mantra_ids: list[str] = Field(default_factory=list, max_length=10)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=64)
    history: list[TurnIn] = Field(default_factory=list, max_length=20)


def _sse(event: StreamEvent) -> str:
    return f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def _single(event: StreamEvent) -> StreamingResponse:
    async def one() -> AsyncIterator[str]:
        yield _sse(event)

    return _stream_response(one())


def _stream_response(body: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(
        body,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/v1/ask")
async def ask(body: AskIn, request: Request, current: StateDep) -> StreamingResponse:
    config = current.config
    request_id = uuid.uuid4().hex
    voice = messages.guess_voice(body.question)
    question = body.question.strip()[: config.limits.question_max_chars]

    if current.services is None:
        return _single(
            DoneEvent(
                request_id=request_id,
                decision=Decision.BLOCKED,
                message=messages.text("busy", voice),
            )
        )
    mode = await current.mode.get()
    if mode == "off":
        return _single(
            DoneEvent(
                request_id=request_id,
                decision=Decision.BLOCKED,
                message=messages.text("closed", voice),
            )
        )
    salt = current.settings.secret("admin_token") or ""
    ip_hash = asklog.hash_ip(_client_ip(request), salt) if config.logging.hash_ip else None
    if await over_limit(current.engine, ip_hash, config.rate_limits):
        return _single(
            DoneEvent(
                request_id=request_id,
                decision=Decision.BLOCKED,
                message=messages.text("limited", voice),
            )
        )

    services = current.services
    if mode == "approved_only":
        services = replace(services, approved_only=True)
    history = [
        Turn(question=turn.question, mantra_ids=tuple(turn.mantra_ids))
        for turn in body.history[-config.limits.turns_remembered :]
    ]
    run = AnswerRun(question, history=history, services=services, request_id=request_id)
    await asklog.open_row(
        current.engine,
        request_id=request_id,
        question=question,
        session_id=body.session_id,
        ip_hash=ip_hash,
    )
    models = {role: spec.model for role, spec in services.gateway.config.roles.items()}

    async def events() -> AsyncIterator[str]:
        try:
            async with aclosing(run.events()) as stream:
                async for event in stream:
                    if await request.is_disconnected():
                        break  # closing the stream cancels the checks still running
                    yield _sse(event)
        finally:
            try:
                await asklog.close_row(
                    current.engine,
                    run.trace,
                    models=models,
                    pipeline_version=services.pipeline.version,
                )
            except SQLAlchemyError as error:
                log.error("ask_log_failed", request_id=request_id, error=type(error).__name__)

    return _stream_response(events())


# ---------------------------------------------------------------- mantra page


@app.get("/v1/mantras/{mantra_id:path}")
async def mantra_page(mantra_id: str, current: StateDep) -> dict[str, Any]:
    services = current.services
    if services is None:
        raise HTTPException(status_code=503, detail="not ready")
    mantras = await services.library.mantras([mantra_id])
    if mantra_id not in mantras:
        raise HTTPException(status_code=404, detail="no such mantra")
    records = (await services.library.records([mantra_id], searched_only=False))[mantra_id]
    works = await services.library.works()
    mantra = mantras[mantra_id]
    return {
        "mantra": mantra.model_dump(mode="json"),
        "reference": reference_for(mantra_id, url_pattern=services.url_pattern).model_dump(),
        "commentaries": [
            {
                "record_id": record.record_id,
                "work_id": record.work_id,
                "commentator": works[record.work_id].title
                if record.work_id in works
                else record.work_id,
                "lang": record.lang,
                "fields": [
                    {"role": f.role.value, "column": f.column, "lang": f.lang, "text": f.text}
                    for f in record.fields
                ],
            }
            for record in records
        ],
    }


# ---------------------------------------------------------------- feedback


class FeedbackIn(BaseModel):
    request_id: str = Field(max_length=64)
    rating: int = Field(ge=-1, le=1)
    reason: str | None = Field(default=None, max_length=100)
    comment: str | None = Field(default=None, max_length=2000)


@app.post("/v1/feedback")
async def feedback(body: FeedbackIn, current: StateDep) -> dict[str, bool]:
    stored = await review.add_feedback(
        current.engine,
        request_id=body.request_id,
        rating=body.rating,
        reason=body.reason,
        comment=body.comment,
    )
    if not stored:
        raise HTTPException(status_code=404, detail="unknown request_id")
    return {"stored": True}


# ---------------------------------------------------------------- review (admin)


def require_admin(
    current: StateDep, x_admin_token: Annotated[str | None, Header()] = None
) -> State:
    expected = current.settings.secret("admin_token")
    if not current.config.review.enabled or not expected:
        raise HTTPException(status_code=404, detail="not found")
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="admin token required")
    return current


AdminDep = Annotated[State, Depends(require_admin)]


@app.get("/v1/review/recent")
async def review_recent(
    current: AdminDep, limit: int = 50, decision: str | None = None
) -> list[dict[str, Any]]:
    return await review.recent_answers(current.engine, limit=min(limit, 200), decision=decision)


class ApproveIn(BaseModel):
    request_id: str = Field(max_length=64)
    approved_by: str = Field(min_length=1, max_length=100)
    question: str | None = Field(default=None, max_length=2000)


@app.post("/v1/review/approve")
async def review_approve(body: ApproveIn, current: AdminDep) -> dict[str, Any]:
    if current.services is None:
        raise HTTPException(status_code=503, detail="not ready")
    try:
        approval = await review.approve(
            current.engine,
            current.services.gateway,
            request_id=body.request_id,
            approved_by=body.approved_by,
            question=body.question,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"answer_id": approval.answer_id, "question": approval.question}


class ModeIn(BaseModel):
    mode: str


@app.post("/v1/review/mode")
async def review_mode(body: ModeIn, current: AdminDep) -> dict[str, str]:
    if body.mode not in current.config.modes:
        raise HTTPException(status_code=422, detail=f"mode must be one of {current.config.modes}")
    await current.mode.set(body.mode)
    return {"mode": body.mode}


# ---------------------------------------------------------------- the chat page

if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
