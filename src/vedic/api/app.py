"""The API service.

    uv run poe api      start it on http://127.0.0.1:8010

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

Behind a proxy (Caddy on the server, #46) the address is the visitor's only when uvicorn trusts
the proxy's X-Forwarded-For: it does by default for a proxy on 127.0.0.1. For a proxy in its own
container, start uvicorn with `--forwarded-allow-ips <the proxy's address>`. Otherwise every
visitor shares the proxy's address in the rate limits and the admin lockout. The stream carries
`X-Accel-Buffering: no` and `Cache-Control: no-cache`, so no proxy holds its events back.

The log is structlog on the console of the process (the window of `uv run poe api`). There is
no log file.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, Literal, Protocol

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from vedic import __version__
from vedic.answer.understand import Turn
from vedic.api import ready, review, wiring
from vedic.api.sessions import SessionTurns, answer_as_shown
from vedic.api.shown import ShownAnswer
from vedic.api.stream import blocked, client_event, safe_error, sse, summary_planned
from vedic.guard import accesslog, content, privacy
from vedic.guard.admin import FailedAttempts
from vedic.guard.limits import REPORTS, Limits, RateLimiter
from vedic.guard.modes import Mode, ModeReader
from vedic.llm import for_a_visitor, ledger
from vedic.ops.approved import DbApprovedStore
from vedic.ops.audit import add_feedback, record_question

log = structlog.get_logger("vedic.api")

MAX_QUESTION_CHARS = 1000  # ARCHITECTURE 11


class Pipeline(Protocol):
    """(question, request ID, earlier turns of the session, operating mode) -> the events."""

    def __call__(
        self,
        question: str,
        request_id: str,
        earlier: Sequence[Turn] = (),
        *,
        mode: Mode = ...,
        may_pay: bool = ...,
        detailed: bool = ...,
    ) -> AsyncIterator[Any]: ...


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Wire the live pipeline in at start, when VEDIC_API_SCOPE names a scope."""
    scope = os.environ.get(wiring.SCOPE_ENV, "").strip()
    if scope and app.state.pipeline is None:
        # The committee's approved answers are served too (D2.5); measured runs never use them.
        # One store for the pipeline and the review routes, which clear its cache on a decision.
        noted: dict[str, Any] = {}
        app.state.pipeline = await wiring.live_pipeline(
            wiring.scope_from(scope),
            approved=app.state.approved_store,
            redact_contacts=app.state.redact_contacts,  # as the intake, one setting
            on_services=lambda services: noted.update(
                arms=list(getattr(services, "arms", ())),
                summary=getattr(services, "summary", None) is not None,
            ),
        )
        # What was wired, for /readyz: the scope and the search arms a question will use.
        app.state.wired = {"scope": scope, "arms": noted.get("arms", [])}
        # D-78: whether session C's build_services turned the summary on top on, so a
        # question's first stage can tell the page that a summary may come.
        app.state.summary_on = bool(noted.get("summary"))
        log.info("pipeline_wired", scope=scope, summary=app.state.summary_on)
        # The injection filter's model, when it is in place, loads now and not on the first
        # question: a second or more on the CPU (#168).
        guard = await asyncio.to_thread(app.state.guard)
        log.info("guard_wired", guard=guard.name, ready=guard.ready().ready)
    yield


accesslog.install()  # uvicorn's access lines hold a hash of the address, never the address
app = FastAPI(title="Vedic chatbot", version=__version__, lifespan=lifespan)
app.state.pipeline = None
app.state.wired = None  # the scope and the search arms, once the live pipeline is wired
app.state.summary_on = False  # D-78: the wired services write a summary on top (C's switch)
app.state.db_ping = ready.database_ok  # /readyz asks the database with it; a test hands in its own
app.state.turns = SessionTurns()
app.state.limits = RateLimiter(Limits.from_config())  # config/app.yaml rate_limits
app.state.mode = ModeReader()  # the operating mode, read on every request (vedic.guard.modes)
# Reports have limiters of their own, so a report never uses up a question, and limits of their
# own (config/app.yaml report_limits), kept when the questions' are off.
app.state.report_limits = RateLimiter(Limits.from_config(section=REPORTS))
# (request_id, kind, session_id, note) -> the report's ID: ops.feedback
app.state.feedback = add_feedback
# (request_id, session_id, earlier turns, record, shown): ops.ask_log, the file as fallback
app.state.audit = record_question
# The review API and the page of numbers (D2.5, X4.1), behind the admin tokens
app.state.review = review.Review()
app.state.approved_store = DbApprovedStore()
app.state.admin_attempts = FailedAttempts()
# The content guard for questions (#168): the injection filter, or the absent guard that
# blocks nothing until its threshold, files and packages are in place (vedic.guard.content).
app.state.guard = content.current_guard
# D-67's redaction of a visitor's contact details, off since D-71 (vedic.guard.privacy)
app.state.redact_contacts = privacy.redact_contacts_on()
app.include_router(review.router)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    session_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    detailed: bool = False  # the page's "Detailed answer" button: the deep path for this question


class ReportRequest(BaseModel):
    """The page's "Report this answer" button: the answer's request ID, a kind, a short note."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    kind: Literal["wrong", "unclear", "offensive", "other"]
    note: str | None = Field(default=None, max_length=500)
    session_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """The process is up. It says nothing about whether a question can be answered: that is
    /readyz (vedic.api.ready)."""
    return {"status": "ok", "version": __version__}


@app.get("/readyz", response_model=None)
async def readyz(request: Request) -> JSONResponse:
    """Whether POST /v1/ask can do its work now, and with what: 200 when it can, 503 when it
    cannot. The body names the pipeline, the database, the search arms, a lexical fallback
    and the operating mode (vedic.api.ready)."""
    body = await ready.check(request.app.state)
    return JSONResponse(status_code=200 if body["ready"] else 503, content=body)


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

    reader = request.app.state.mode
    # The mode is read from ops.flags at most once in 10 s. In a worker thread, so a slow or
    # unreachable database never holds up the event loop and the other requests (C, #171).
    mode = await asyncio.to_thread(reader)
    # False only when the day's spend reaches the visitor's cap, which is none since the lead's
    # words of 10 Dec (spend.visitor_daily_cap_usd: null), so today always True.
    may_pay = not getattr(reader, "capped", False)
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
    # D-71 reversed D-67: a visitor's e-mail addresses and phone numbers are kept as typed.
    # With config/app.yaml's privacy.redact_contacts on, they are redacted here, after the
    # length check and before anything is stored or read, so no audit row, question log,
    # earlier turn or model call holds them; the earlier turns too, by the same rule.
    redact: bool = request.app.state.redact_contacts
    question = privacy.kept(body.question, redact=redact)
    detailed = body.detailed
    turns: SessionTurns = request.app.state.turns
    earlier = [
        turn.model_copy(update={"question": privacy.kept(turn.question, redact=redact)})
        for turn in turns.earlier(session_id)
    ]

    # The injection filter (#168), before the pipeline and its paid calls: the question, and a
    # follow-up's earlier questions with it. A verdict of "could not check" lets it pass.
    started = time.perf_counter()
    guard: content.ContentGuard = request.app.state.guard()
    verdict = await guard.check(
        content.GuardInput(
            kind="question",
            text=question,
            earlier=tuple(content.Turn(role="visitor", text=t.question) for t in earlier),
        )
    )
    if content.withholds(verdict):
        log.info(
            "question_blocked", request_id=request_id, guard=verdict.guard, score=verdict.score
        )
        return _blocked(
            request, request_id, session_id, question, earlier, started, mode, may_pay, detailed
        )

    async def events() -> AsyncIterator[str]:
        asked_back: str | None = None  # a clarifying question, the turn's answer when there is one
        drawn = ShownAnswer()  # the answer as the page draws it, for the review (D2.5)
        # D-78: the first stage says a summary may come, when one can: the switch is on and the
        # question may pay in normal mode. Past the cap the pipeline asks approved_only.
        planned: bool = request.app.state.summary_on and mode == "normal" and may_pay
        try:
            # Every model call of this question carries its request ID in the call log, the
            # selector's, the embeddings' and the support checks' included, so a question's
            # whole cost can be read from the log (`ledger.spent_by_tag`, audit 5.2). They count
            # under the visitor's cap and not under our own jobs' cap (`for_a_visitor`, D-c).
            with ledger.tagged(request_id), for_a_visitor():
                async for event in pipeline(
                    question, request_id, earlier, mode=mode, may_pay=may_pay, detailed=detailed
                ):
                    kind = getattr(event, "kind", None)
                    out = client_event(event, request_id)
                    if planned and out.event == "stage":
                        out, planned = summary_planned(out), False
                    drawn.add(out)
                    if kind in ("done", "error"):
                        record = getattr(event, "record", None)
                        if record is not None:  # every answer writes an audit row (rule 11)
                            # In a worker thread: the row goes to the database, and a slow or
                            # hanging database must hold up this answer only, never the event
                            # loop and the other visitors' streams (audit 5.3).
                            await asyncio.to_thread(
                                request.app.state.audit,
                                request_id,
                                session_id,
                                earlier,
                                record,
                                drawn.body(),
                            )
                    if kind == "clarify" and event.clarify is not None:
                        asked_back = event.clarify.question
                    elif kind == "done":  # the turn as the user saw it, for a follow-up (2.3)
                        turns.remember(
                            session_id, question, answer_as_shown(drawn.body(), asked_back)
                        )
                    yield sse(out)
        except Exception as error:  # the API returns the safe reply and logs the error
            log.error("ask_failed", request_id=request_id, error=type(error).__name__)
            yield sse(safe_error(request_id))
        finally:
            ledger.take_spent(request_id)  # the sum lives in the call log: nothing is kept here

    headers = {
        "X-Request-ID": request_id,
        "X-Session-ID": session_id,
        "Cache-Control": "no-cache",
        # A proxy such as nginx would otherwise hold the events back and send them at the end.
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)


def _blocked(
    request: Request,
    request_id: str,
    session_id: str,
    question: str,
    earlier: Sequence[Turn],
    started: float,
    mode: str,
    may_pay: bool,
    detailed: bool,
) -> StreamingResponse:
    """The fixed refusal of a question the injection filter withheld (ARCHITECTURE 13): one
    `done`, decision blocked, in the question's language. The pipeline never runs and nothing
    is paid. Its audit row is written as for every answer (rule 11), the filter's time under
    the stage `injection_filter`. The turn is not remembered for a follow-up."""
    from vedic.answer.language import reply_language  # session C's rule for code's own replies
    from vedic.answer.pipeline import AskRecord
    from vedic.answer.replies import fixed_reply
    from vedic.contracts.models import Decision

    language, script = reply_language(question)
    out = blocked(request_id, language, script, fixed_reply("blocked", language, script))
    ms = int((time.perf_counter() - started) * 1000)
    record = AskRecord(
        request_id=request_id,
        question=question,
        mode=mode,
        may_pay=may_pay,
        detailed=detailed,
        language=language,
        decision=Decision.BLOCKED,
        stage_ms={"injection_filter": ms},
        ms_to_end=ms,
    )
    drawn = ShownAnswer()
    drawn.add(out)

    async def events() -> AsyncIterator[str]:
        try:
            await asyncio.to_thread(
                request.app.state.audit, request_id, session_id, earlier, record, drawn.body()
            )
        except Exception as error:  # the refusal still goes out; the log names the failure
            log.error("audit_failed", request_id=request_id, error=type(error).__name__)
        yield sse(out)

    headers = {
        "X-Request-ID": request_id,
        "X-Session-ID": session_id,
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)


@app.post("/v1/report", response_model=None)
async def report(request: Request, body: ReportRequest) -> JSONResponse:
    """Store a visitor's report on an answer in ops.feedback, for the review screen. The note
    is the visitor's own text: it is stored, never logged."""
    limiter: RateLimiter = request.app.state.report_limits
    address = request.client.host if request.client is not None else "unknown"
    refusal = limiter.check(address, body.session_id or f"report-{body.request_id}")
    if refusal is not None:
        return JSONResponse(
            status_code=429,
            content={
                "detail": "Too many reports. Please wait.",
                "message_key": refusal.message_key,
            },
            headers={"Retry-After": str(refusal.retry_after_s)},
        )
    # The note is free text a visitor types: kept as typed since D-71, its contact details
    # redacted before it is stored when the setting is on, as the question's at /v1/ask.
    redact: bool = request.app.state.redact_contacts
    note = privacy.kept(body.note, redact=redact) if body.note is not None else None
    try:
        # In a worker thread, as the audit row is: a slow database holds up this report only.
        new_id = await asyncio.to_thread(
            request.app.state.feedback,
            body.request_id,
            body.kind,
            session_id=body.session_id,
            note=note,
        )
    except Exception as error:  # the store is down: say so, and log only the class
        log.error("report_failed", request_id=body.request_id, error=type(error).__name__)
        return JSONResponse(
            status_code=503,
            content={"detail": "The report could not be stored.", "message_key": "report.failed"},
        )
    log.info("report_stored", request_id=body.request_id, kind=body.kind, report_id=new_id)
    return JSONResponse(status_code=201, content={"id": new_id})
