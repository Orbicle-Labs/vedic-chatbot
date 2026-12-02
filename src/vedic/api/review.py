"""The review API and the page of numbers (tasks D2.5 and X4.1), in the shapes agreed with
session X on #101 and its fake (web/fake/admin.ts).

    GET  /v1/review/items?kind=draft&limit=50&cursor=…   one page of one kind, newest first
    GET  /v1/review/items/{id}                            one item, its passages and its history
    POST /v1/review/items/{id}/approve   {"note": …}      a draft or a reported answer
    POST /v1/review/items/{id}/retire    {"reason": …}    an approved answer, a draft, or reports
    GET  /v1/ops/numbers?days=14                          the page of numbers

Every route needs `Authorization: Bearer <token>` (vedic.guard.admin). Every refusal is
`{"message_key": "admin.…"}`: 401 unauthorized, 404 not_found, 409 wrong_status, 422
bad_request, 429 too_many, 503 store_down. Logs carry IDs, the reviewer's label and an error's
class, never a token, a question or an answer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cache
from typing import Any

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from vedic.guard.admin import FailedAttempts, parse_tokens, reviewer_for
from vedic.ops import approved

log = structlog.get_logger("vedic.api")
router = APIRouter()

MAX_TEXT = 500
MAX_DAYS = 90


def _settings_tokens() -> dict[str, str]:
    from vedic.core.config import get_settings

    secret = get_settings().admin_tokens
    return parse_tokens(secret.get_secret_value() if secret else None)


def _embed_question(question: str) -> list[float] | None:
    """The standalone question's vector, as session C's match embeds a new question. Runs in a
    worker thread. A failed call (no key, the cap) leaves the answer on the exact match only."""
    from vedic.answer.approved import EMBED_DIM, question_text  # session C's
    from vedic.llm import GatewayError, embed

    async def go() -> list[float]:
        vectors = await embed([question_text(question)], dim=EMBED_DIM)
        return list(vectors.vectors[0])

    try:
        return asyncio.run(go())
    except GatewayError as error:
        log.warning("approved_not_embedded", error=type(error).__name__)
        return None


@dataclass
class Review:
    """What the routes call. Tests hand in fakes."""

    list_items: Callable[..., tuple[list[dict[str, Any]], str | None]] = approved.list_items
    get_item: Callable[..., dict[str, Any]] = approved.get_item
    approve: Callable[..., str] = approved.approve
    retire: Callable[..., None] = approved.retire
    numbers: Callable[..., dict[str, Any]] = approved.numbers
    embed_question: Callable[[str], list[float] | None] = _embed_question
    tokens: Callable[[], Mapping[str, str]] = field(default=cache(_settings_tokens))


def _refuse(status: int, key: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"message_key": f"admin.{key}"})


# Why an answer cannot be approved, because it cannot be served whole (audit 2.1): session C's
# `unservable` codes, and `unreadable` for a stored row that could not be read. The review
# screen names each by its code. Anything else goes out as `unknown`, so no free text reaches
# the page; the log keeps the whole reason.
UNSERVABLE_REASONS = frozenset(
    {
        "decision_unknown",
        "no_sentence",
        "parts_mismatch",
        "part_unknown",
        "sentence_uncited",
        "citation_unnumbered",
        "unreadable",
    }
)


def unservable_reason(why: str) -> str:
    """The code the page is told: `unreadable:KeyError` is `unreadable`, an unknown value is
    `unknown`."""
    code = why.split(":", 1)[0].strip()
    return code if code in UNSERVABLE_REASONS else "unknown"


def _refused(error: approved.ReviewError) -> JSONResponse:
    """A store's refusal as its message key: not_found is 404, the others 409. An answer that
    cannot be served whole has its own key and its reason's code, so the screen can say why
    (session X's point, audit 2.1); reloading would not help it."""
    key: str = error.key
    if key == "unservable":
        return JSONResponse(
            status_code=409,
            content={"message_key": "admin.unservable", "reason": unservable_reason(error.why)},
        )
    return _refuse(404 if key == "not_found" else 409, key)


def _reviewer(request: Request) -> str | JSONResponse:
    """The reviewer's label, or the refusal to send."""
    attempts: FailedAttempts = request.app.state.admin_attempts
    address = request.client.host if request.client is not None else "unknown"
    if attempts.blocked(address):
        return _refuse(429, "too_many")
    review: Review = request.app.state.review
    who = reviewer_for(request.headers.get("authorization"), review.tokens())
    if who is None:
        attempts.failed(address)
        return _refuse(401, "unauthorized")
    return who


def _decided(request: Request) -> None:
    """A decision takes effect at once: the served store reads its answers again."""
    store = getattr(request.app.state, "approved_store", None)
    if store is not None:
        store.forget()


async def _call(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run a store call in a thread; map its refusals and failures to responses."""
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except approved.ReviewError as error:
        log.info("review_refused", key=error.key, why=error.why)
        return _refused(error)
    except Exception as error:  # the database is down: say so, log only the class
        log.error("review_store_down", error=type(error).__name__)
        return _refuse(503, "store_down")


def _int(value: str | None, default: int) -> int | None:
    if value is None or value == "":
        return default
    return int(value) if value.isdigit() else None


@router.get("/v1/review/items", response_model=None)
async def list_items(request: Request) -> JSONResponse | dict[str, Any]:
    who = _reviewer(request)
    if isinstance(who, JSONResponse):
        return who
    kind = request.query_params.get("kind", "")
    asked = _int(request.query_params.get("limit"), approved.MAX_PAGE)
    if kind not in approved.KINDS:
        return _refuse(422, "bad_request")
    limit = max(1, min(approved.MAX_PAGE, asked or approved.MAX_PAGE))
    review: Review = request.app.state.review
    found = await _call(review.list_items, kind, limit, request.query_params.get("cursor"))
    if isinstance(found, JSONResponse):
        return found
    items, following = found
    return {"items": items, "next_cursor": following}


@router.get("/v1/review/items/{item_id}", response_model=None)
async def get_item(request: Request, item_id: str) -> JSONResponse | dict[str, Any]:
    who = _reviewer(request)
    if isinstance(who, JSONResponse):
        return who
    review: Review = request.app.state.review
    found = await _call(review.get_item, item_id)
    return found if isinstance(found, JSONResponse) else dict(found)


async def _body(request: Request, field_name: str, required: bool) -> str | JSONResponse | None:
    """The one text field of an action's body: present only if allowed, at most 500 chars."""
    try:
        body = await request.json() if await request.body() else {}
    except ValueError:
        return _refuse(422, "bad_request")
    if not isinstance(body, dict) or any(key != field_name for key in body):
        return _refuse(422, "bad_request")
    text = body.get(field_name)
    if text is None:
        return _refuse(422, "bad_request") if required else None
    if not isinstance(text, str) or len(text) > MAX_TEXT or (required and not text.strip()):
        return _refuse(422, "bad_request")
    return text.strip() or None


@router.post("/v1/review/items/{item_id}/approve", response_model=None)
async def approve(request: Request, item_id: str) -> JSONResponse | dict[str, Any]:
    who = _reviewer(request)
    if isinstance(who, JSONResponse):
        return who
    note = await _body(request, "note", required=False)
    if isinstance(note, JSONResponse):
        return note
    review: Review = request.app.state.review
    done = await _call(review.approve, item_id, who, note, embed_question=review.embed_question)
    if isinstance(done, JSONResponse):
        return done
    _decided(request)
    log.info("review_approved", item_id=item_id, approved_answer_id=done, reviewer=who)
    found = await _call(review.get_item, item_id)
    return found if isinstance(found, JSONResponse) else dict(found)


@router.post("/v1/review/items/{item_id}/retire", response_model=None)
async def retire(request: Request, item_id: str) -> JSONResponse | dict[str, Any]:
    who = _reviewer(request)
    if isinstance(who, JSONResponse):
        return who
    reason = await _body(request, "reason", required=True)
    if isinstance(reason, JSONResponse):
        return reason
    review: Review = request.app.state.review
    done = await _call(review.retire, item_id, who, reason or "")
    if isinstance(done, JSONResponse):
        return done
    _decided(request)
    log.info("review_retired", item_id=item_id, reviewer=who)
    found = await _call(review.get_item, item_id)
    return found if isinstance(found, JSONResponse) else dict(found)


@router.api_route(
    "/v1/review/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], response_model=None
)
async def unknown(request: Request, rest: str) -> JSONResponse:
    """Any other review path: the token first, as everywhere, then not found."""
    who = _reviewer(request)
    return who if isinstance(who, JSONResponse) else _refuse(404, "not_found")


@router.get("/v1/ops/numbers", response_model=None)
async def ops_numbers(request: Request) -> JSONResponse | dict[str, Any]:
    who = _reviewer(request)
    if isinstance(who, JSONResponse):
        return who
    days = _int(request.query_params.get("days"), 14)
    if days is None or not 1 <= days <= MAX_DAYS:
        return _refuse(422, "bad_request")
    review: Review = request.app.state.review
    found = await _call(review.numbers, days)
    return found if isinstance(found, JSONResponse) else dict(found)
